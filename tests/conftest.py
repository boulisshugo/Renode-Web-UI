from __future__ import annotations

from pathlib import Path

import pytest

from renode_web_ui.core import default_registry
from renode_web_ui.runtime.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
FAKE_RENODE = ROOT / "tools" / "fake_renode.py"
EXAMPLE_PLUGINS = ROOT / "examples" / "plugins"


@pytest.fixture
def registry():
    return default_registry()


@pytest.fixture
def fake_settings(tmp_path) -> Settings:
    return Settings(renode_path=str(FAKE_RENODE), workspace_dir=str(tmp_path / "ws"), command_timeout=20)
