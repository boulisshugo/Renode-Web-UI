"""Put the built executable, the user guide and examples in a zip to hand to users.

Run after PyInstaller (build.bat / build_windows.ps1 do it):
    python packaging/make_release.py      -> dist/renode-web-ui-<version>-<os>.zip
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def version() -> str:
    text = (ROOT / "renode_web_ui" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def main() -> int:
    exe_name = "renode-web-ui.exe" if sys.platform == "win32" else "renode-web-ui"
    exe = DIST / exe_name
    if not exe.is_file():
        print(f"{exe} not found: run PyInstaller first.")
        return 1
    os_name = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    out = DIST / f"renode-web-ui-{version()}-{os_name}.zip"
    top = f"renode-web-ui-{version()}"
    preset_example = {
        "_comment": "Rename to renode-web-ui.settings.json to give every new user these settings. "
                    "Relative paths are relative to this folder. Remove the keys you do not need.",
        "renode_path": "C:/Program Files/Renode/bin/Renode.exe",
        "plugin_dirs": [],
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, f"{top}/{exe_name}")
        z.write(ROOT / "docs" / "USER_GUIDE.md", f"{top}/USER_GUIDE.md")
        for f in sorted((ROOT / "examples" / "projects").glob("*.json")):
            z.write(f, f"{top}/examples/{f.name}")
        z.writestr(f"{top}/renode-web-ui.settings.example.json", json.dumps(preset_example, indent=2) + "\n")
    print(f"Release: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
