"""Locating and launching Renode."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .settings import Settings, exe_dir

_IS_WINDOWS = sys.platform == "win32"


def candidate_paths(settings: Settings) -> list[Path]:
    out: list[Path] = []
    if settings.renode_path:
        out.append(Path(settings.renode_path))
    if os.environ.get("RENODE_PATH"):
        out.append(Path(os.environ["RENODE_PATH"]))
    here = exe_dir()
    if here is not None:  # a Renode shipped in a folder next to the exe
        for rel in ("renode/Renode.exe", "renode/bin/Renode.exe", "renode/renode", "Renode/Renode.exe"):
            out.append(here / rel)
    for name in ("renode", "Renode", "renode.exe", "Renode.exe"):
        found = shutil.which(name)
        if found:
            out.append(Path(found))
    if _IS_WINDOWS:
        for base in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                                  os.environ.get("LOCALAPPDATA"))):
            for rel in ("Renode/bin/Renode.exe", "Renode/Renode.exe", "Programs/Renode/bin/Renode.exe"):
                out.append(Path(base) / rel)
    else:
        out += [Path("/opt/renode/renode"), Path("/usr/bin/renode")]
    return out


def find_renode(settings: Settings) -> Path | None:
    for p in candidate_paths(settings):
        if p.is_file():
            return p.resolve()  # Renode runs from another folder: a relative path would break
    return None


def base_command(exe: Path) -> list[str]:
    """``.py`` files (e.g. the fake Renode used for tests/demos) run with Python."""
    if exe.suffix.lower() == ".py":
        python = sys.executable
        if getattr(sys, "frozen", False):  # inside the PyInstaller exe, sys.executable is the app itself
            python = shutil.which("python") or shutil.which("python3") or "python"
        return [python, str(exe)]
    return [str(exe)]


_flag_cache: dict[str, dict[str, bool]] = {}


def detect_flags(exe: Path) -> dict[str, bool]:
    """Which command-line flags this Renode version knows (they were renamed
    over time, e.g. --disable-xwt became --disable-gui)."""
    key = str(exe)
    if key in _flag_cache:
        return _flag_cache[key]
    text = ""
    try:
        proc = subprocess.run(
            base_command(exe) + ["--help"],
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW if _IS_WINDOWS else 0,  # type: ignore[attr-defined]
        )
        text = proc.stdout + proc.stderr
    except (OSError, subprocess.SubprocessError):
        pass
    flags = {f: f in text for f in ("--disable-gui", "--disable-xwt", "--hide-log", "--port", "--plain")}
    _flag_cache[key] = flags
    return flags


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class LaunchSpec:
    args: list[str]
    monitor_port: int
    cwd: Path


def build_launch(settings: Settings, exe: Path, monitor_port: int, cwd: Path) -> LaunchSpec:
    flags = detect_flags(exe)
    args = base_command(exe)
    args += ["--port" if flags.get("--port") or not any(flags.values()) else "-P", str(monitor_port)]
    if settings.headless:
        if flags.get("--disable-gui"):
            args.append("--disable-gui")
        elif flags.get("--disable-xwt"):
            args.append("--disable-xwt")
    if flags.get("--hide-log"):
        args.append("--hide-log")
    if flags.get("--plain"):
        args.append("--plain")  # no colours in the Monitor
    args += settings.extra_args
    return LaunchSpec(args, monitor_port, cwd)


class RenodeProcess:
    """A Renode child process whose output goes to a file."""

    def __init__(self, spec: LaunchSpec, output_file: Path):
        self.spec = spec
        self.output_file = output_file
        self.proc: subprocess.Popen | None = None
        self._job = None

    def start(self) -> None:
        self.output_file.parent.mkdir(parents=True, exist_ok=True)
        out = open(self.output_file, "wb")
        kwargs: dict = {}
        if _IS_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True
        try:
            self.proc = subprocess.Popen(
                self.spec.args,
                cwd=self.spec.cwd,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                **kwargs,
            )
        finally:
            out.close()
        if _IS_WINDOWS:
            from .winjob import assign_kill_on_close_job

            self._job = assign_kill_on_close_job(self.proc)

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    @property
    def returncode(self) -> int | None:
        return None if self.proc is None else self.proc.poll()

    def output_tail(self, max_chars: int = 4000) -> str:
        try:
            return self.output_file.read_text(encoding="utf-8", errors="replace")[-max_chars:]
        except OSError:
            return ""

    def kill(self) -> None:
        if self.alive:
            assert self.proc is not None
            self.proc.kill()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:  # pragma: no cover
                pass
