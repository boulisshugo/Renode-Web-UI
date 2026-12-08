"""Application settings (where Renode is, plugin folders, ...), stored per user.

Where they live (first match wins):

1. ``RENODE_WEB_UI_HOME`` (environment variable);
2. **portable mode**: a folder ``renode-web-ui-data`` next to the ``.exe``;
3. ``%APPDATA%\\renode-web-ui`` on Windows, ``~/.config/renode-web-ui`` elsewhere.

**Preset**: a ``renode-web-ui.settings.json`` placed next to the ``.exe`` gives the
starting values for users who have no settings yet (e.g. the Renode path of a
company install). Relative paths in it are relative to the ``.exe``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


PORTABLE_DIR = "renode-web-ui-data"
PRESET_FILE = "renode-web-ui.settings.json"


def exe_dir() -> Path | None:
    """Folder of the packaged executable, or None when running from Python."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def app_home() -> Path:
    env = os.environ.get("RENODE_WEB_UI_HOME")
    if env:
        return Path(env)
    here = exe_dir()
    if here is not None and (here / PORTABLE_DIR).is_dir():
        return here / PORTABLE_DIR
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "renode-web-ui"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "renode-web-ui"


class Settings(BaseModel):
    renode_path: str = Field(
        "",
        title="Renode executable",
        description="Renode.exe (or renode). Empty = auto-detect. A .py file is run with Python (see tools/fake_renode.py).",
        json_schema_extra={"ui": {"widget": "file", "accept": [".exe", ".py", ""]}},
    )
    extra_args: list[str] = Field(
        default_factory=list,
        title="Extra Renode arguments",
        description="Added to the command line, e.g. --console.",
    )
    headless: bool = Field(
        True,
        title="Run Renode headless",
        description="Hide Renode's own windows (Monitor, analyzers). UART output is shown in this UI instead.",
    )
    monitor_line_ending: Literal["crlf", "lf", "cr"] = Field(
        "crlf", title="Monitor line ending", description="Sent after each Monitor command."
    )
    command_timeout: float = Field(60.0, title="Monitor command timeout (s)", ge=1)
    plugin_dirs: list[str] = Field(
        default_factory=list,
        title="Plugin folders",
        description="Folders with extra sections (*.py). Restart the app after changing.",
        json_schema_extra={"ui": {"item_widget": "file", "directory": True}},
    )
    workspace_dir: str = Field(
        "",
        title="Workspace folder",
        description="Where generated scripts and logs of live runs go. Empty = <settings folder>/workspace.",
        json_schema_extra={"ui": {"widget": "file", "directory": True}},
    )
    logo_path: str = Field(
        "",
        title="Header logo",
        description="Image shown at the top of the page (SVG/PNG). Empty = the Renode logo.",
        json_schema_extra={"ui": {"widget": "file", "accept": [".svg", ".png", ".jpg", ".jpeg", ".webp"]}},
    )
    error_patterns: list[str] = Field(
        default_factory=lambda: [
            "There was an error",
            "Could not",
            "No such command",
            "Invalid",
            "Exception",
            "Error:",
        ],
        title="Monitor error patterns",
        description="Monitor output containing one of these marks the command as failed.",
    )

    @property
    def line_ending(self) -> str:
        return {"crlf": "\r\n", "lf": "\n", "cr": "\r"}[self.monitor_line_ending]

    @property
    def workspace(self) -> Path:
        p = Path(self.workspace_dir) if self.workspace_dir else app_home() / "workspace"
        p.mkdir(parents=True, exist_ok=True)
        return p


def settings_path() -> Path:
    return app_home() / "settings.json"


def preset_path() -> Path | None:
    here = exe_dir()
    return here / PRESET_FILE if here is not None else None


def load_settings(path: Path | None = None, preset: Path | None = None) -> Settings:
    """The user's settings; without them, the preset next to the exe; else defaults."""
    path = path or settings_path()
    if path.exists():
        try:
            return Settings.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:  # corrupt file: fall back to defaults, keep the file
            pass
    preset = preset or preset_path()
    if preset is not None and preset.is_file():
        try:
            return _relative_to(Settings.model_validate_json(preset.read_text(encoding="utf-8")), preset.parent)
        except Exception:
            pass
    return Settings()


def _relative_to(settings: Settings, base: Path) -> Settings:
    """Make the preset's relative paths absolute (the exe's working folder varies)."""

    def fix(value: str) -> str:
        return str(base / value) if value and not Path(value).is_absolute() else value

    settings.renode_path = fix(settings.renode_path)
    settings.workspace_dir = fix(settings.workspace_dir)
    settings.logo_path = fix(settings.logo_path)
    settings.plugin_dirs = [fix(d) for d in settings.plugin_dirs]
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.model_dump(mode="json"), indent=2), encoding="utf-8")
