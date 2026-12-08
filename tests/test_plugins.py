from __future__ import annotations

import pytest
from pydantic import BaseModel

from renode_web_ui.core import (
    Phase,
    Registry,
    Section,
    default_project,
    default_registry,
    generate,
    import_resc,
    project_from_json,
)
from renode_web_ui.core.project import ProjectError

from .conftest import EXAMPLE_PLUGINS


def test_example_plugins_load_and_work():
    reg = default_registry([EXAMPLE_PLUGINS])
    assert reg.load_errors == []
    assert "network" in reg and "led_panel" in reg
    assert reg.get("led_panel").describe()["ui_script"] == "/ext/led_panel.js"

    p = default_project(reg)
    p.models["machine"].platforms = ["a.repl"]
    from renode_web_ui_plugins.network import Switch  # registered module name

    p.models["network"].switches = [Switch(name="sw", nics=["sysbus.eth"])]
    text = generate(reg, p).text
    assert text.index('emulation CreateSwitch "sw"') < text.index("mach create")
    assert "connector Connect sysbus.eth sw" in text

    imported, _ = import_resc(reg, text)
    assert imported.models["network"].switches == [Switch(name="sw", nics=["sysbus.eth"])]
    assert imported.models["snippets"].items == []


def test_plugin_can_replace_a_builtin(tmp_path):
    (tmp_path / "my_debug.py").write_text(
        "from pydantic import BaseModel\n"
        "from renode_web_ui.core import Section, Phase\n"
        "class Cfg(BaseModel):\n"
        "    port: int = 1234\n"
        "class MyDebug(Section):\n"
        "    id = 'debug'\n"
        "    title = 'My debug'\n"
        "    model = Cfg\n"
        "    def emit(self, cfg, ctx):\n"
        "        ctx.add(Phase.DEBUG, f'machine StartGdbServer {cfg.port} true')\n",
        encoding="utf-8",
    )
    reg = default_registry([tmp_path])
    assert reg.get("debug").title == "My debug"
    p = default_project(reg)
    p.models["machine"].platforms = ["a.repl"]
    assert "machine StartGdbServer 1234 true" in generate(reg, p).text


def test_broken_plugin_is_reported_not_fatal(tmp_path):
    (tmp_path / "broken.py").write_text("raise RuntimeError('boom')", encoding="utf-8")
    (tmp_path / "empty.py").write_text("x = 1", encoding="utf-8")
    reg = default_registry([tmp_path, tmp_path / "missing"])
    assert len(reg.load_errors) == 3
    assert "machine" in reg


def test_register_function_style(tmp_path):
    (tmp_path / "with_register.py").write_text(
        "from pydantic import BaseModel\n"
        "from renode_web_ui.core import Section\n"
        "class C(BaseModel):\n    x: int = 0\n"
        "class S(Section):\n    id='s1'\n    title='S1'\n    model=C\n"
        "def register(registry):\n    registry.register(S)\n",
        encoding="utf-8",
    )
    reg = default_registry([tmp_path])
    assert "s1" in reg


def test_unknown_sections_are_preserved(registry):
    data = default_project(registry).to_json()
    data["sections"]["from_a_missing_plugin"] = {"keep": [1, 2, 3]}
    p = project_from_json(registry, data)
    assert p.to_json()["sections"]["from_a_missing_plugin"] == {"keep": [1, 2, 3]}


def test_invalid_project_data_reports_section(registry):
    data = default_project(registry).to_json()
    data["sections"]["debug"] = {"port": "not a number"}
    with pytest.raises(ProjectError) as exc:
        project_from_json(registry, data)
    assert "debug" in exc.value.errors


def test_section_without_required_attributes_is_rejected():
    class Bad(Section):
        title = "x"

    with pytest.raises(TypeError):
        Registry().register(Bad)


def test_minimal_section_in_code():
    class Cfg(BaseModel):
        enabled: bool = True

    class Hello(Section[Cfg]):
        id = "hello"
        title = "Hello"
        model = Cfg

        def emit(self, cfg, ctx):
            if cfg.enabled:
                ctx.add(Phase.POST_START, 'echo "hello"')

    reg = Registry()
    reg.register(Hello)
    assert "echo \"hello\"" in generate(reg, default_project(reg), header=False).text
