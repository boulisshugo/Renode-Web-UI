"""Command line entry point: ``python -m renode_web_ui`` or ``renode-web-ui``."""

from __future__ import annotations

import argparse
import contextlib
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__


DEFAULT_PORT = 8765


def port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def pick_port(host: str, wanted: int | None) -> int:
    """The port asked for; by default 8765, or the next free one (a second window may be open)."""
    if wanted is not None:
        return wanted
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 20):
        if port_is_free(host, port):
            return port
    return DEFAULT_PORT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="renode-web-ui", description="Browser GUI for Renode .resc scripts")
    ap.add_argument("project", nargs="?", type=Path,
                    help="configuration (.renode.json) or .resc to open, e.g. a file dropped on the .exe")
    ap.add_argument("--host", default="127.0.0.1", help="interface to bind (default: localhost only)")
    ap.add_argument("--port", type=int, default=None,
                    help=f"HTTP port (default {DEFAULT_PORT}, or the next free one)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--no-token", action="store_true",
                    help="disable the access token (only for development on a trusted machine)")
    ap.add_argument("--settings", type=Path, help="settings file (default: per-user config folder)")
    ap.add_argument("--plugins", type=Path, action="append", default=[],
                    help="extra plugin folder (can be repeated)")
    ap.add_argument("--renode", help="Renode executable (overrides the settings for this session)")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    with contextlib.suppress(AttributeError, ValueError):  # show messages at once, even when redirected
        sys.stdout.reconfigure(line_buffering=True)

    import uvicorn

    from .core.registry import default_registry
    from .runtime.settings import load_settings, settings_path
    from .server.app import create_app

    project = args.project.expanduser().resolve() if args.project else None
    if project is not None and not project.is_file():
        print(f"Configuration not found: {project}")
        project = None

    settings_file = args.settings or settings_path()
    settings = load_settings(settings_file)
    if args.renode:
        settings.renode_path = args.renode
    registry = default_registry([*settings.plugin_dirs, *args.plugins])
    for err in registry.load_errors:
        print(f"[plugins] {err}")

    token = None if args.no_token else secrets.token_urlsafe(16)
    app = create_app(registry, settings, settings_file, token, initial_project=project)

    port = pick_port(args.host, args.port)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{port}/"
    if token:
        url += f"?token={token}"
    print(f"Renode Web UI {__version__} - open {url}")
    print(f"Settings: {settings_file}")
    if getattr(sys, "frozen", False):
        print("Close this window to stop the application.")
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: listening on a non-local interface; anyone with the token can run code in Renode.")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=args.host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
