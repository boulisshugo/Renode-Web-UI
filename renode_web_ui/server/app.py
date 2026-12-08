"""HTTP/WebSocket API and static frontend."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import secrets
import string
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__
from ..core.project import Project, ProjectError, project_from_json, save_project_file
from ..core.reader import import_resc
from ..core.registry import Registry, default_registry
from ..core.section import SNIPPET_PHASES
from ..core.writer import generate
from ..runtime.hub import Hub
from ..runtime.recent import RecentFiles
from ..runtime.renode import find_renode
from ..runtime.session import SessionError, SimulationSession, probe_platform
from ..runtime.settings import Settings, load_settings, save_settings, settings_path

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
DEFAULT_LOGO = STATIC_DIR / "img" / "renode-logo.svg"


class AppState:
    def __init__(self, registry: Registry, settings: Settings, settings_file: Path | None, token: str | None,
                 initial_project: Path | None = None):
        self.registry = registry
        self.settings = settings
        self.settings_file = settings_file
        self.token = token
        self.recent = RecentFiles(settings_file.parent / "recent.json" if settings_file else None)
        # a configuration given on the command line (or dropped on the exe), opened once by the page
        self.initial_project = initial_project
        self.hub = Hub()
        self.session = SimulationSession(registry, lambda: self.settings, self.hub)


# -- request bodies ------------------------------------------------------------------
class ProjectBody(BaseModel):
    project: dict[str, Any]
    project_path: str | None = None


class ImportBody(BaseModel):
    text: str
    name: str = "imported"


class PathBody(BaseModel):
    path: str


class SaveBody(BaseModel):
    path: str
    project: dict[str, Any]
    export_resc: bool = True


class ExportBody(BaseModel):
    path: str
    project: dict[str, Any]


class CommandBody(BaseModel):
    command: str


def create_app(
    registry: Registry | None = None,
    settings: Settings | None = None,
    settings_file: Path | None = None,
    token: str | None = None,
    initial_project: Path | None = None,
) -> FastAPI:
    if settings is None:
        settings_file = settings_file or settings_path()
        settings = load_settings(settings_file)
    registry = registry or default_registry(settings.plugin_dirs)
    state = AppState(registry, settings, settings_file, token, initial_project)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        with contextlib.suppress(Exception):
            await state.session.stop()

    app = FastAPI(title="Renode Web UI", version=__version__, lifespan=lifespan)
    app.state.ui = state

    def check_token(request: Request) -> None:
        if state.token is None:
            return
        given = request.headers.get("x-token") or request.query_params.get("token")
        if not given or not secrets.compare_digest(given, state.token):
            raise HTTPException(401, "missing or invalid token")

    auth = [Depends(check_token)]

    def parse_project(data: dict[str, Any]) -> Project:
        try:
            return project_from_json(state.registry, data)
        except ProjectError as exc:
            raise HTTPException(422, {"message": str(exc), "errors": exc.errors}) from exc

    def issues_json(issues) -> list[dict[str, str]]:
        return [{"section": i.section, "message": i.message, "severity": i.severity} for i in issues]

    @app.exception_handler(SessionError)
    async def _session_error(_: Request, exc: SessionError):
        return JSONResponse({"detail": {"message": str(exc), "details": exc.details}}, status_code=409)

    # -- metadata ---------------------------------------------------------------------
    @app.get("/api/meta", dependencies=auth)
    def meta() -> dict[str, Any]:
        renode = find_renode(state.settings)
        return {
            "version": __version__,
            "sections": [s.describe() for s in state.registry.sections()],
            "snippet_positions": list(SNIPPET_PHASES),
            "plugin_errors": state.registry.load_errors,
            "renode": str(renode) if renode else None,
            "platform": sys.platform,
        }

    @app.get("/api/project/default", dependencies=auth)
    def default_project_route() -> dict[str, Any]:
        from ..core.project import default_project

        return default_project(state.registry).to_json()

    # -- script generation / import ---------------------------------------------------
    @app.post("/api/resc/generate", dependencies=auth)
    def generate_route(body: ProjectBody) -> dict[str, Any]:
        gen = generate(state.registry, parse_project(body.project))
        return {
            "text": gen.text,
            "issues": issues_json(gen.issues),
            "streams": [s.__dict__ for s in gen.streams],
        }

    @app.post("/api/resc/import", dependencies=auth)
    def import_route(body: ImportBody) -> dict[str, Any]:
        try:
            project, issues = import_resc(state.registry, body.text, body.name)
        except ValueError as exc:
            raise HTTPException(400, f"Could not parse the script: {exc}") from exc
        return {"project": project.to_json(), "issues": issues_json(issues)}

    @app.post("/api/resc/export", dependencies=auth)
    def export_route(body: ExportBody) -> dict[str, Any]:
        gen = generate(state.registry, parse_project(body.project))
        path = Path(body.path)
        path.write_text(gen.text, encoding="utf-8")
        return {"path": str(path), "issues": issues_json(gen.issues)}

    # -- project files ----------------------------------------------------------------
    def open_project(path: Path) -> dict[str, Any]:
        if not path.is_file():
            state.recent.remove(path)
            raise HTTPException(404, f"{path} not found")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise HTTPException(400, f"Cannot read {path}: {exc}") from exc
        if path.suffix.lower() == ".resc":
            project, issues = import_resc(state.registry, text, path.stem)
            state.recent.add(path)
            return {"project": project.to_json(), "path": None, "imported_from": str(path),
                    "issues": issues_json(issues)}
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise HTTPException(400, f"{path.name} is not a configuration file: {exc}") from exc
        if not isinstance(data, dict) or "sections" not in data:
            raise HTTPException(400, f"{path.name} is not a Renode Web UI configuration file")
        project = parse_project(data)
        state.recent.add(path)
        return {"project": project.to_json(), "path": str(path.resolve()), "issues": []}

    @app.post("/api/project/open", dependencies=auth)
    def open_route(body: PathBody) -> dict[str, Any]:
        return open_project(Path(body.path).expanduser())

    @app.get("/api/project/initial", dependencies=auth)
    def initial_route() -> dict[str, Any]:
        """The configuration passed on the command line, once (a page reload keeps the user's edits)."""
        path, state.initial_project = state.initial_project, None
        if path is None:
            return {"project": None}
        try:
            return open_project(path)
        except HTTPException as exc:
            return {"project": None, "error": exc.detail}

    @app.get("/api/project/recent", dependencies=auth)
    def recent_route() -> dict[str, Any]:
        return {"items": state.recent.entries()}

    @app.post("/api/project/recent/remove", dependencies=auth)
    def recent_remove(body: PathBody) -> dict[str, Any]:
        state.recent.remove(body.path)
        return {"items": state.recent.entries()}

    @app.post("/api/project/save", dependencies=auth)
    def save_route(body: SaveBody) -> dict[str, Any]:
        project = parse_project(body.project)
        path = Path(body.path)
        if not path.name.endswith(".json"):
            path = path.with_name(path.name + ".renode.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        save_project_file(project, path)
        state.recent.add(path)
        out: dict[str, Any] = {"path": str(path.resolve())}
        if body.export_resc:
            resc = path.with_name(path.name.removesuffix(".json").removesuffix(".renode") + ".resc")
            gen = generate(state.registry, project)
            resc.write_text(gen.text, encoding="utf-8")
            out["resc"] = str(resc)
            out["issues"] = issues_json(gen.issues)
        return out

    # -- settings ---------------------------------------------------------------------
    @app.get("/api/settings", dependencies=auth)
    def get_settings() -> dict[str, Any]:
        return {
            "settings": state.settings.model_dump(mode="json"),
            "schema": Settings.model_json_schema(),
            "file": str(state.settings_file) if state.settings_file else None,
            "detected_renode": str(find_renode(state.settings) or "") or None,
        }

    @app.put("/api/settings", dependencies=auth)
    def put_settings(body: dict[str, Any]) -> dict[str, Any]:
        state.settings = Settings.model_validate(body)
        if state.settings_file:
            save_settings(state.settings, state.settings_file)
        return get_settings()

    # -- file browser -----------------------------------------------------------------
    @app.get("/api/fs/list", dependencies=auth)
    def fs_list(path: str = "", accept: str = "") -> dict[str, Any]:
        roots = _roots()
        p = Path(path).expanduser() if path else Path.home()
        if p.is_file():
            p = p.parent
        if not p.is_dir():
            raise HTTPException(404, f"{p} is not a folder")
        exts = [e.lower() for e in accept.split(",") if e]
        entries = []
        try:
            children = sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        for c in children:
            if c.name.startswith("."):
                continue
            try:
                is_dir = c.is_dir()
            except OSError:
                continue
            if not is_dir and exts and c.suffix.lower() not in exts:
                continue
            entries.append({"name": c.name, "path": str(c), "dir": is_dir})
        parent = str(p.parent) if p.parent != p else None
        return {"path": str(p), "parent": parent, "entries": entries, "roots": roots, "sep": os.sep}

    # -- live run ---------------------------------------------------------------------
    @app.get("/api/run/status", dependencies=auth)
    def run_status() -> dict[str, Any]:
        return state.session.status()

    @app.post("/api/run/start", dependencies=auth)
    async def run_start(body: ProjectBody) -> dict[str, Any]:
        project = parse_project(body.project)
        pdir = Path(body.project_path).parent if body.project_path else None
        return await state.session.start(project, pdir)

    @app.post("/api/run/stop", dependencies=auth)
    async def run_stop() -> dict[str, Any]:
        return await state.session.stop()

    @app.post("/api/run/command", dependencies=auth)
    async def run_command(body: CommandBody) -> dict[str, Any]:
        res = await state.session.command(body.command)
        return {"command": res.command, "output": res.output, "ok": res.ok, "prompt": res.prompt}

    @app.post("/api/platform/peripherals", dependencies=auth)
    async def platform_peripherals(body: ProjectBody) -> dict[str, Any]:
        """Peripherals of the running machine, or of a temporary Renode otherwise."""
        if state.session.active and state.session.monitor:
            items = await state.session.peripherals()
        else:
            pdir = Path(body.project_path).parent if body.project_path else None
            items = await probe_platform(state.registry, state.settings, parse_project(body.project), pdir)
        return {"peripherals": [p.to_json() for p in items]}

    # -- websocket --------------------------------------------------------------------
    @app.websocket("/ws")
    async def ws(websocket: WebSocket, token: str | None = Query(None)) -> None:
        if state.token is not None and (not token or not secrets.compare_digest(token, state.token)):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        queue = state.hub.subscribe(replay=True)
        await websocket.send_json({"channel": "status", "data": state.session.status()})

        async def pump() -> None:
            while True:
                msg = await queue.get()
                await websocket.send_json(msg)

        task = asyncio.create_task(pump())
        try:
            while True:
                msg = await websocket.receive_json()
                kind = msg.get("type")
                if kind == "send":
                    await state.session.send(str(msg.get("channel")), str(msg.get("data", "")))
                elif kind == "command":
                    try:
                        await state.session.command(str(msg.get("data", "")))
                    except Exception as exc:  # shown in the console, never kills the socket
                        state.hub.publish("monitor", f"\n[error] {exc}\n")
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            task.cancel()
            state.hub.unsubscribe(queue)

    # -- frontend ---------------------------------------------------------------------
    @app.get("/ext/{section_id}.js", dependencies=[])
    def ext_script(section_id: str):
        if section_id not in state.registry:
            raise HTTPException(404)
        script = state.registry.get(section_id).ui_script
        if not script or not Path(script).is_file():
            raise HTTPException(404)
        return FileResponse(script, media_type="text/javascript")

    @app.get("/branding/logo")
    def branding_logo():
        """Header logo: Settings -> Header logo, or the bundled Renode logo."""
        custom = Path(state.settings.logo_path) if state.settings.logo_path else None
        logo = custom if custom and custom.is_file() else DEFAULT_LOGO
        return FileResponse(logo, headers={"Cache-Control": "no-cache"})

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def _roots() -> list[str]:
    if sys.platform == "win32":
        return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    return ["/", str(Path.home())]
