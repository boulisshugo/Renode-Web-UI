"""Command line entry point: ``python -m renode_web_ui`` or ``renode-web-ui``."""

from __future__ import annotations

import argparse
import secrets
import threading
import webbrowser
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="renode-web-ui", description="Browser GUI for Renode .resc scripts")
    ap.add_argument("--host", default="127.0.0.1", help="interface to bind (default: localhost only)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--no-token", action="store_true",
                    help="disable the access token (only for development on a trusted machine)")
    ap.add_argument("--settings", type=Path, help="settings file (default: per-user config folder)")
    ap.add_argument("--plugins", type=Path, action="append", default=[],
                    help="extra plugin folder (can be repeated)")
    ap.add_argument("--renode", help="Renode executable (overrides the settings for this session)")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    import uvicorn

    from .core.registry import default_registry
    from .runtime.settings import load_settings, settings_path
    from .server.app import create_app

    settings_file = args.settings or settings_path()
    settings = load_settings(settings_file)
    if args.renode:
        settings.renode_path = args.renode
    registry = default_registry([*settings.plugin_dirs, *args.plugins])
    for err in registry.load_errors:
        print(f"[plugins] {err}")

    token = None if args.no_token else secrets.token_urlsafe(16)
    app = create_app(registry, settings, settings_file, token)

    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    if token:
        url += f"?token={token}"
    print(f"Renode Web UI {__version__} - open {url}")
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: listening on a non-local interface; anyone with the token can run code in Renode.")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
