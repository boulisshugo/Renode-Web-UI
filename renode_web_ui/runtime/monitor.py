"""Async client for the Renode Monitor exposed with ``renode -P <port>``.

The Monitor speaks a minimal telnet: it sends IAC negotiation bytes, ANSI
colours, echoes what it receives and prints a prompt like ``(mcu) `` when it is
ready for the next command. This client strips the noise and returns the text
printed between a command and the next prompt.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass

IAC = 255
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]|\x1b[=>]")
# a line consisting only of "(machine-name) " is the prompt
_PROMPT = re.compile(r"^\(([^()\r\n]+)\) ?$", re.MULTILINE)


def strip_telnet(data: bytes, state: dict) -> bytes:
    """Remove telnet IAC sequences (stateful across chunks)."""
    out = bytearray()
    i = 0
    pending = state.get("pending", b"")
    data = pending + data
    state["pending"] = b""
    while i < len(data):
        b = data[i]
        if b != IAC:
            out.append(b)
            i += 1
            continue
        if i + 1 >= len(data):
            state["pending"] = data[i:]
            break
        cmd = data[i + 1]
        if cmd == IAC:  # escaped 0xFF
            out.append(IAC)
            i += 2
        elif cmd in (251, 252, 253, 254):  # WILL WONT DO DONT <opt>
            if i + 2 >= len(data):
                state["pending"] = data[i:]
                break
            i += 3
        elif cmd == 250:  # SB ... IAC SE
            end = data.find(bytes([IAC, 240]), i + 2)
            if end == -1:
                state["pending"] = data[i:]
                break
            i = end + 2
        else:
            i += 2
    return bytes(out)


def clean_text(text: str) -> str:
    text = _ANSI.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # apply backspaces from line editing echo
    while "\x08" in text:
        new = re.sub(r"[^\n\x08]\x08", "", text, count=1)
        if new == text:
            text = text.replace("\x08", "")
            break
        text = new
    return text


@dataclass
class CommandResult:
    command: str
    output: str
    ok: bool
    prompt: str


class MonitorError(RuntimeError):
    pass


class MonitorClient:
    def __init__(
        self,
        line_ending: str = "\r\n",
        error_patterns: list[str] | None = None,
        on_output: Callable[[str], None] | None = None,
    ):
        self.line_ending = line_ending
        self.error_patterns = error_patterns or ["There was an error", "Could not", "No such command"]
        self.on_output = on_output
        self.prompt = ""
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._buf = ""
        self._changed = asyncio.Event()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._telnet_state: dict = {}
        self.closed = asyncio.Event()

    # -- connection -----------------------------------------------------------------
    async def connect(self, host: str, port: int, timeout: float = 60.0, alive: Callable[[], bool] | None = None) -> None:
        """Connect, retrying until Renode has opened the port, then wait for the prompt."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        last_exc: Exception | None = None
        while loop.time() < deadline:
            if alive is not None and not alive():
                raise MonitorError("Renode exited before its Monitor was reachable")
            try:
                self._reader, self._writer = await asyncio.open_connection(host, port)
                break
            except OSError as exc:
                last_exc = exc
                await asyncio.sleep(0.25)
        else:
            raise MonitorError(f"could not connect to the Monitor on {host}:{port}: {last_exc}")
        self._task = asyncio.create_task(self._read_loop())
        await self._wait_prompt(since=0, timeout=max(1.0, deadline - loop.time()))
        await self._settle()

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:
                pass
        if self._task is not None:
            self._task.cancel()

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self.closed.is_set()

    # -- commands -------------------------------------------------------------------
    async def execute(self, command: str, timeout: float = 60.0) -> CommandResult:
        if not self.connected:
            raise MonitorError("Monitor is not connected")
        async with self._lock:
            await self._settle()
            start = len(self._buf)
            assert self._writer is not None
            self._writer.write((command + self.line_ending).encode("utf-8"))
            await self._writer.drain()
            end = await self._wait_prompt(since=start, timeout=timeout)
            raw = self._buf[start:end]
            await self._settle()
        output = self._strip_echo(raw, command)
        ok = not any(p.lower() in output.lower() for p in self.error_patterns)
        return CommandResult(command, output, ok, self.prompt)

    # -- internals ------------------------------------------------------------------
    async def _read_loop(self) -> None:
        assert self._reader is not None
        try:
            while True:
                data = await self._reader.read(4096)
                if not data:
                    break
                text = clean_text(strip_telnet(data, self._telnet_state).decode("utf-8", "replace"))
                if not text:
                    continue
                self._buf += text
                if len(self._buf) > 2_000_000:  # keep memory bounded
                    self._buf = self._buf[-1_000_000:]
                if self.on_output:
                    self.on_output(text)
                self._changed.set()
        finally:
            self.closed.set()
            self._changed.set()

    async def _wait_prompt(self, since: int, timeout: float) -> int:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            m = _PROMPT.search(self._buf, since)
            if m:
                self.prompt = m.group(1)
                return m.start()
            if self.closed.is_set():
                raise MonitorError("Monitor connection closed")
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise MonitorError("timed out waiting for the Monitor prompt")
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), remaining)
            except asyncio.TimeoutError:
                pass

    async def _settle(self, quiet: float = 0.05) -> None:
        """Wait until the Monitor has been silent for ``quiet`` seconds (drops
        extra prompts, e.g. when both CR and LF are interpreted as Enter)."""
        while True:
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), quiet)
            except asyncio.TimeoutError:
                return
            if self.closed.is_set():
                return

    @staticmethod
    def _strip_echo(raw: str, command: str) -> str:
        lines = raw.split("\n")
        while lines and not lines[0].strip():
            lines.pop(0)
        if lines and lines[0].strip().endswith(command.strip()):  # echoed command
            lines.pop(0)
        return "\n".join(lines).strip("\n")
