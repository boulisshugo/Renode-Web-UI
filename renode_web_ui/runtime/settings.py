"""Application settings (where Renode is, plugin folders, ...), stored per user.

Windows: ``%APPDATA%\\renode-web-ui\\settings.json``; elsewhere
``~/.config/renode-web-ui/settings.json``. Override with ``RENODE_WEB_UI_HOME``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


def app_home() -> Path:
    env = os.environ.get("RENODE_WEB_UI_HOME")
    if env:
        return Path(env)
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


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_path()
    if path.exists():
        try:
            return Settings.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:  # corrupt file: fall back to defaults, keep the file
            pass
    return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.model_dump(mode="json"), indent=2), encoding="utf-8")
