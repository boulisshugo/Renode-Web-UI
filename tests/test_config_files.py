"""Configuration files for end users: recent list, opening a file given at start-up,
paths relative to the configuration, preset/portable settings, the command line."""

from __future__ import annotations

import json
import re
import socket
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from renode_web_ui.core import default_project, generate
from renode_web_ui.core.section import RuntimeInfo
from renode_web_ui.runtime import settings as settings_mod
from renode_web_ui.runtime.recent import RecentFiles
from renode_web_ui.sections.firmware import FirmwareImage
from renode_web_ui.server.app import create_app

from .test_api import TOKEN, client, sample_project  # noqa: F401  (client is a fixture)


# -- recent list ---------------------------------------------------------------------
def test_recent_files_dedupe_limit_and_persist(tmp_path):
    store = tmp_path / "recent.json"
    r = RecentFiles(store, limit=3)
    for name in ("a", "b", "c", "a", "d"):
        r.add(tmp_path / f"{name}.renode.json")
    assert [e["name"] for e in r.entries()] == ["d.renode.json", "a.renode.json", "c.renode.json"]
    assert [e["name"] for e in RecentFiles(store).entries()] == ["d.renode.json", "a.renode.json", "c.renode.json"]
    r.remove(tmp_path / "a.renode.json")
    assert len(r.entries()) == 2
    assert r.entries()[0]["exists"] is False


def test_save_and_open_fill_the_recent_list(client, tmp_path):
    project = sample_project(client)
    saved = client.post("/api/project/save", json={"path": str(tmp_path / "board"), "project": project}).json()
    assert saved["path"].endswith("board.renode.json")
    items = client.get("/api/project/recent").json()["items"]
    assert [i["path"] for i in items] == [saved["path"]] and items[0]["exists"]

    other = tmp_path / "other.renode.json"
    other.write_text(Path(saved["path"]).read_text())
    client.post("/api/project/open", json={"path": str(other)})
    assert [i["name"] for i in client.get("/api/project/recent").json()["items"]] == [
        "other.renode.json", "board.renode.json"]
    # stored next to the settings file, so it survives a restart
    assert len(json.loads((tmp_path / "recent.json").read_text())) == 2

    other.unlink()  # opening a file that disappeared removes it from the list
    assert client.post("/api/project/open", json={"path": str(other)}).status_code == 404
    assert [i["name"] for i in client.get("/api/project/recent").json()["items"]] == ["board.renode.json"]

    left = client.post("/api/project/recent/remove", json={"path": saved["path"]}).json()["items"]
    assert left == []


def test_open_rejects_json_that_is_not_a_configuration(client, tmp_path):
    f = tmp_path / "package.json"
    f.write_text('{"name": "x"}')
    res = client.post("/api/project/open", json={"path": str(f)})
    assert res.status_code == 400 and "not a Renode Web UI configuration" in res.text


# -- file given on the command line ----------------------------------------------------
def test_initial_project_is_opened_once(registry, fake_settings, tmp_path):
    cfg = tmp_path / "demo.renode.json"
    project = default_project(registry, "from the command line")
    cfg.write_text(json.dumps(project.to_json()))
    app = create_app(registry, fake_settings, tmp_path / "settings.json", TOKEN, initial_project=cfg)
    with TestClient(app, headers={"X-Token": TOKEN}) as c:
        first = c.get("/api/project/initial").json()
        assert first["project"]["name"] == "from the command line"
        assert first["path"] == str(cfg.resolve())
        assert c.get("/api/project/initial").json() == {"project": None}  # a reload keeps the user's edits
        assert c.get("/api/project/recent").json()["items"][0]["path"] == str(cfg.resolve())


def test_initial_resc_is_imported(registry, fake_settings, tmp_path):
    script = tmp_path / "board.resc"
    script.write_text("mach create\nmachine LoadPlatformDescription @platforms/cpus/stm32f4.repl\n")
    app = create_app(registry, fake_settings, None, TOKEN, initial_project=script)
    with TestClient(app, headers={"X-Token": TOKEN}) as c:
        res = c.get("/api/project/initial").json()
    assert res["imported_from"] == str(script) and res["path"] is None
    assert res["project"]["sections"]["machine"]["platforms"] == ["platforms/cpus/stm32f4.repl"]


def test_initial_project_error_is_reported(registry, fake_settings, tmp_path):
    bad = tmp_path / "broken.renode.json"
    bad.write_text("{not json")
    app = create_app(registry, fake_settings, None, TOKEN, initial_project=bad)
    with TestClient(app, headers={"X-Token": TOKEN}) as c:
        res = c.get("/api/project/initial").json()
    assert res["project"] is None and "not a configuration file" in res["error"]


# -- paths relative to the configuration -----------------------------------------------
def test_relative_paths_resolved_against_the_configuration_folder(registry, tmp_path):
    (tmp_path / "fw").mkdir()
    (tmp_path / "fw" / "app.elf").write_bytes(b"\x7fELF")
    (tmp_path / "board.repl").write_text("")
    p = default_project(registry)
    p.models["machine"].platforms = ["board.repl", "platforms/cpus/stm32f4.repl"]
    p.models["firmware"].images = [FirmwareImage(kind="elf", path="fw/app.elf")]

    def value(text, name):
        return re.search(rf"^\${name}\s+\?= (.*)$", text, re.MULTILINE).group(1)

    saved = generate(registry, p).text  # what is written next to the configuration: unchanged
    assert value(saved, "fw0") == "@fw/app.elf" and value(saved, "platform") == "@board.repl"

    run = generate(registry, p, RuntimeInfo(base_dir=str(tmp_path))).text  # what a live run uses
    base = tmp_path.as_posix()
    assert value(run, "fw0") == f"@{base}/fw/app.elf"
    assert value(run, "platform") == f"@{base}/board.repl"
    assert value(run, "platform1") == "@platforms/cpus/stm32f4.repl"  # Renode's own file: left alone


def test_live_run_uses_the_configuration_folder(client, tmp_path):
    (tmp_path / "app.elf").write_bytes(b"\x7fELF")
    project = sample_project(client)
    project["sections"]["firmware"]["images"] = [{"kind": "elf", "path": "app.elf"}]
    status = client.post("/api/run/start", json={"project": project,
                                                 "project_path": str(tmp_path / "x.renode.json")}).json()
    try:
        script = Path(status["script"]).read_text()
    finally:
        client.post("/api/run/stop")
    assert f"@{tmp_path.as_posix()}/app.elf" in script


# -- preset and portable settings ------------------------------------------------------
def test_preset_settings_used_when_the_user_has_none(tmp_path):
    preset = tmp_path / "exe" / "renode-web-ui.settings.json"
    preset.parent.mkdir()
    preset.write_text(json.dumps({"renode_path": "renode/Renode.exe", "plugin_dirs": ["plugins"],
                                  "headless": False}))
    user = tmp_path / "home" / "settings.json"

    s = settings_mod.load_settings(user, preset=preset)
    assert s.renode_path == str(preset.parent / "renode" / "Renode.exe")
    assert s.plugin_dirs == [str(preset.parent / "plugins")]
    assert s.headless is False

    settings_mod.save_settings(s, user)
    user.write_text(user.read_text().replace('"headless": false', '"headless": true'))
    assert settings_mod.load_settings(user, preset=preset).headless is True  # the user's own file wins


def test_portable_mode_and_preset_next_to_the_exe(tmp_path, monkeypatch):
    exe = tmp_path / "app" / "renode-web-ui.exe"
    exe.parent.mkdir()
    monkeypatch.delenv("RENODE_WEB_UI_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert settings_mod.preset_path() == exe.parent / "renode-web-ui.settings.json"
    assert settings_mod.app_home() != exe.parent / "renode-web-ui-data"
    (exe.parent / "renode-web-ui-data").mkdir()
    assert settings_mod.app_home() == exe.parent / "renode-web-ui-data"
    assert settings_mod.settings_path() == exe.parent / "renode-web-ui-data" / "settings.json"


def test_renode_next_to_the_exe_is_found(tmp_path, monkeypatch):
    from renode_web_ui.runtime import renode

    exe = tmp_path / "renode-web-ui.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert tmp_path / "renode" / "Renode.exe" in renode.candidate_paths(settings_mod.Settings())


# -- command line ------------------------------------------------------------------------
def test_command_line_opens_the_given_configuration(tmp_path, monkeypatch, registry):
    import uvicorn

    from renode_web_ui import __main__ as cli

    cfg = tmp_path / "demo.renode.json"
    cfg.write_text(json.dumps(default_project(registry, "cli").to_json()))
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, **kw: seen.update(app=app, port=port))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["demo.renode.json", "--no-browser", "--settings", str(tmp_path / "s.json"), "--port", "9123"]) == 0
    assert seen["port"] == 9123
    assert seen["app"].state.ui.initial_project == cfg.resolve()


def test_default_port_moves_on_when_taken(monkeypatch):
    from renode_web_ui import __main__ as cli

    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        taken = busy.getsockname()[1]
        monkeypatch.setattr(cli, "DEFAULT_PORT", taken)
        assert cli.pick_port("127.0.0.1", None) != taken
        assert cli.pick_port("127.0.0.1", 5555) == 5555


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("RENODE_WEB_UI_HOME", str(tmp_path / "home"))
