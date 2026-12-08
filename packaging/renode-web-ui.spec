# PyInstaller recipe for the single-file executable.
#   Windows: double-click build.bat (or .\packaging\build_windows.ps1)
#   Any OS:  python -m pip install -r requirements-package.txt
#            python -m PyInstaller --noconfirm packaging/renode-web-ui.spec   -> dist/renode-web-ui(.exe)
# Works from a plain source checkout: the package does not need to be pip-installed.
# ruff: noqa  (PyInstaller injects Analysis, PYZ, EXE, SPECPATH)

import os
import re
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
NAME = "renode-web-ui"


def app_version():
    with open(os.path.join(ROOT, "renode_web_ui", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__\s*=\s*"([^"]+)"', f.read()).group(1)


def windows_version_info(version):
    """File properties shown by Explorer (Properties -> Details)."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

    nums = tuple((list(map(int, re.findall(r"\d+", version)))[:4] + [0, 0, 0, 0])[:4])
    strings = {
        "FileDescription": "Renode Web UI - browser GUI for Renode simulations",
        "ProductName": "Renode Web UI",
        "FileVersion": version,
        "ProductVersion": version,
        "OriginalFilename": f"{NAME}.exe",
        "InternalName": NAME,
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in strings.items()])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


IS_WINDOWS = sys.platform == "win32"

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    # the frontend (HTML/CSS/JS/logo) is data, not Python: list it explicitly
    datas=[(os.path.join(ROOT, "renode_web_ui", "static"), os.path.join("renode_web_ui", "static"))],
    # uvicorn picks its protocol/loop implementations at runtime
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("renode_web_ui"),
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name=NAME,
    console=True,  # keeps the window that shows the URL and lets the user stop the server
    # the Renode icon (tools/packaging in the Renode repository, © Antmicro, MIT), see README "Credits"
    icon=os.path.join(SPECPATH, "renode-web-ui.ico") if IS_WINDOWS else None,
    version=windows_version_info(app_version()) if IS_WINDOWS else None,
)
