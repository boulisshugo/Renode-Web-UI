"""A live Renode run: process + Monitor connection + UART/log bridges."""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from pathlib import Path
from typing import Any, Callable

from ..core.project import Project
from ..core.registry import Registry
from ..core.resc import path_literal
from ..core.section import RuntimeInfo
from ..core.writer import generate
from .hub import Hub
from .introspect import PeripheralInfo, parse_peripherals
from .monitor import CommandResult, MonitorClient, MonitorError
from .renode import RenodeProcess, build_launch, find_renode, free_port
from .settings import Settings
from .streams import FileTail, SocketBridge


class SessionError(RuntimeError):
    def __init__(self, message: str, details: Any = None):
        super().__init__(message)
        self.details = details


def safe_name(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "simulation"


class SimulationSession:
    def __init__(self, registry: Registry, settings: Callable[[], Settings], hub: Hub):
        self.registry = registry
        self.settings = settings
        self.hub = hub
        self.state = "idle"
        self.message = ""
        self.process: RenodeProcess | None = None
        self.monitor: MonitorClient | None = None
        self.bridges: dict[str, SocketBridge] = {}
        self.tail: FileTail | None = None
        self.script_path: Path | None = None
        self.log_path: Path | None = None
        self.started_at: float | None = None
        self._watch: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # -- status ---------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "message": self.message,
            "pid": self.process.proc.pid if self.process and self.process.proc else None,
            "script": str(self.script_path) if self.script_path else None,
            "log": str(self.log_path) if self.log_path else None,
            "streams": [
                {"channel": b.spec.channel, "label": b.spec.label, "port": b.spec.port, "mode": b.spec.mode}
                for b in self.bridges.values()
            ],
            "prompt": self.monitor.prompt if self.monitor else None,
            "started_at": self.started_at,
        }

    def _set_state(self, state: str, message: str = "") -> None:
        self.state = state
        self.message = message
        self.hub.publish("status", self.status())

    @property
    def active(self) -> bool:
        return self.state in ("starting", "running", "script_error")

    # -- lifecycle ------------------------------------------------------------------
    async def start(self, project: Project, project_dir: Path | None = None) -> dict[str, Any]:
        async with self._lock:
            if self.active:
                raise SessionError("A simulation is already running; stop it first.")
            settings = self.settings()
            run_dir = settings.workspace / "runs" / safe_name(project.name)
            run_dir.mkdir(parents=True, exist_ok=True)
            default_log = run_dir / "renode.log"
            with contextlib.suppress(OSError):
                default_log.unlink()

            base_dir = str(project_dir.resolve()) if project_dir and project_dir.is_dir() else None
            gen = generate(self.registry, project, RuntimeInfo(default_log_file=str(default_log), base_dir=base_dir))
            if gen.errors:
                raise SessionError(
                    "Fix the errors before running.",
                    [{"section": i.section, "message": i.message} for i in gen.errors],
                )
            self.script_path = run_dir / f"{safe_name(project.name)}.resc"
            self.script_path.write_text(gen.text, encoding="utf-8")

            logging_cfg = project.models.get("logging")
            user_log = getattr(logging_cfg, "log_file", "") if logging_cfg else ""
            cwd = project_dir if project_dir and project_dir.is_dir() else run_dir
            self.log_path = Path(user_log) if user_log else default_log
            if not self.log_path.is_absolute():
                self.log_path = cwd / self.log_path

            exe = find_renode(settings)
            if exe is None:
                raise SessionError("Renode was not found. Set its path in Settings.")

            self.hub.clear("uart:")
            self.hub.clear("log")
            self.hub.clear("monitor")
            self._set_state("starting", f"Launching {exe}")
            spec = build_launch(settings, exe, free_port(), cwd)
            self.process = RenodeProcess(spec, run_dir / "renode-console.txt")
            self.hub.publish("monitor", f"$ {' '.join(spec.args)}\n")
            try:
                self.process.start()
            except OSError as exc:
                self._set_state("failed", f"Could not start Renode: {exc}")
                raise SessionError(self.message) from exc
            self.started_at = time.time()

            self.monitor = MonitorClient(
                settings.line_ending,
                settings.error_patterns,
                on_output=lambda text: self.hub.publish("monitor", text),
            )
            try:
                await self.monitor.connect(
                    "127.0.0.1", spec.monitor_port, timeout=settings.command_timeout,
                    alive=lambda: bool(self.process and self.process.alive),
                )
            except MonitorError as exc:
                tail = self.process.output_tail()
                await self._cleanup(kill=True)
                self._set_state("failed", f"{exc}\n{tail}".strip())
                raise SessionError(self.message) from exc

            self.tail = FileTail(self.log_path, self.hub)
            self.tail.start()
            for s in gen.streams:
                bridge = SocketBridge(s, self.hub)
                self.bridges[s.channel] = bridge
                bridge.start()
            self._watch = asyncio.create_task(self._watch_process())

            try:
                result = await self.monitor.execute(
                    f"include {path_literal(str(self.script_path))}", timeout=settings.command_timeout
                )
            except MonitorError as exc:
                self._set_state("script_error", str(exc))
                return self.status()
            if result.ok:
                self._set_state("running", "Script loaded")
            else:
                self._set_state("script_error", result.output.strip()[-2000:])
            return self.status()

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            if self.process is None:
                self._set_state("idle")
                return self.status()
            self._set_state("stopping")
            if self.monitor and self.monitor.connected:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self.monitor.execute("quit", timeout=5), 6)
            for _ in range(50):
                if not self.process.alive:
                    break
                await asyncio.sleep(0.1)
            await self._cleanup(kill=True)
            self._set_state("idle", "Stopped")
            return self.status()

    async def command(self, command: str) -> CommandResult:
        if not self.monitor or not self.monitor.connected:
            raise SessionError("Renode is not running.")
        self.hub.publish("monitor_cmd", command)
        return await self.monitor.execute(command, timeout=self.settings().command_timeout)

    async def send(self, channel: str, data: str) -> bool:
        bridge = self.bridges.get(channel)
        return await bridge.send(data) if bridge else False

    async def peripherals(self) -> list[PeripheralInfo]:
        result = await self.command("peripherals")
        return parse_peripherals(result.output)

    # -- internals ------------------------------------------------------------------
    async def _watch_process(self) -> None:
        while self.process and self.process.alive:
            await asyncio.sleep(0.5)
        if self.state not in ("stopping", "idle"):
            code = self.process.returncode if self.process else None
            tail = self.process.output_tail(1500) if self.process else ""
            await self._cleanup(kill=False, from_watch=True)
            self._set_state("exited", f"Renode exited (code {code}).\n{tail}".strip())

    async def _cleanup(self, kill: bool, from_watch: bool = False) -> None:
        for b in self.bridges.values():
            await b.stop()
        self.bridges.clear()
        if self.tail:
            await asyncio.sleep(0.3)  # let the last log lines through
            await self.tail.stop()
            self.tail = None
        if self.monitor:
            await self.monitor.close()
            self.monitor = None
        if self.process and kill:
            self.process.kill()
        if self._watch and not from_watch:
            self._watch.cancel()
        self._watch = None
        self.process = None


async def probe_platform(
    registry: Registry, settings: Settings, project: Project, project_dir: Path | None = None
) -> list[PeripheralInfo]:
    """Start a temporary Renode that only loads the platform, list its peripherals."""
    from ..core.registry import Registry as _Registry

    machine = registry.get("machine")
    mini = _Registry()
    mini.register(machine)
    base_dir = str(project_dir.resolve()) if project_dir and project_dir.is_dir() else None
    gen = generate(mini, Project(project.name, {"machine": project.models["machine"]}),
                   RuntimeInfo(base_dir=base_dir), header=False)
    if gen.errors:
        raise SessionError("Fix the Machine tab first.", [i.message for i in gen.errors])
    exe = find_renode(settings)
    if exe is None:
        raise SessionError("Renode was not found. Set its path in Settings.")
    run_dir = settings.workspace / "probe"
    run_dir.mkdir(parents=True, exist_ok=True)
    script = run_dir / "probe.resc"
    script.write_text(gen.text, encoding="utf-8")
    spec = build_launch(settings, exe, free_port(), run_dir)
    proc = RenodeProcess(spec, run_dir / "renode-console.txt")
    proc.start()
    mon = MonitorClient(settings.line_ending, settings.error_patterns)
    try:
        await mon.connect("127.0.0.1", spec.monitor_port, settings.command_timeout, alive=lambda: proc.alive)
        res = await mon.execute(f"include {path_literal(str(script))}", settings.command_timeout)
        if not res.ok:
            raise SessionError("Renode could not load the platform.", res.output)
        res = await mon.execute("peripherals", settings.command_timeout)
        return parse_peripherals(res.output)
    except MonitorError as exc:
        raise SessionError(f"Renode did not answer: {exc}", proc.output_tail()) from exc
    finally:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(mon.execute("quit", timeout=3), 4)
        await mon.close()
        proc.kill()
