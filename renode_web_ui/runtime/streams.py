"""Bridges between Renode and the browser: TCP sockets (UARTs) and the log file."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from ..core.section import StreamSpec
from .hub import Hub


class SocketBridge:
    """Connects to a ``CreateServerSocketTerminal`` port and relays both ways.

    Data from Renode is published on ``spec.channel``; ``send()`` writes to it.
    Connection is retried because the port only opens once the script ran.
    """

    def __init__(self, spec: StreamSpec, hub: Hub):
        self.spec = spec
        self.hub = hub
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                reader, self._writer = await asyncio.open_connection(self.spec.host, self.spec.port)
            except OSError:
                await asyncio.sleep(0.3)
                continue
            self.hub.publish("status", {"stream": self.spec.channel, "connected": True})
            try:
                while True:
                    data = await reader.read(4096)
                    if not data:
                        break
                    self.hub.publish(self.spec.channel, data.decode("latin-1"))
            except OSError:
                pass
            finally:
                self._writer = None
                self.hub.publish("status", {"stream": self.spec.channel, "connected": False})
            await asyncio.sleep(0.5)

    async def send(self, text: str) -> bool:
        if self._writer is None:
            return False
        self._writer.write(text.encode("latin-1", "replace"))
        await self._writer.drain()
        return True

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        if self._writer is not None:
            self._writer.close()


class FileTail:
    """Follows a text file (the Renode log) and publishes new lines."""

    def __init__(self, path: Path, hub: Hub, channel: str = "log", interval: float = 0.2):
        self.path = path
        self.hub = hub
        self.channel = channel
        self.interval = interval
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        pos = 0
        partial = ""
        while True:
            try:
                size = self.path.stat().st_size
                if size < pos:  # truncated / recreated
                    pos = 0
                if size > pos:
                    with open(self.path, "rb") as f:
                        f.seek(pos)
                        chunk = f.read(size - pos)
                    pos = size
                    text = partial + chunk.decode("utf-8", "replace")
                    lines = text.split("\n")
                    partial = lines.pop()
                    for line in lines:
                        self.hub.publish(self.channel, line.rstrip("\r"))
            except FileNotFoundError:
                pass
            await asyncio.sleep(self.interval)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
