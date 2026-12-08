# PyInstaller recipe for the single-file executable.
#   python -m pip install -r requirements-package.txt
#   pyinstaller --noconfirm packaging/renode-web-ui.spec      -> dist/renode-web-ui(.exe)
# Works from a plain source checkout: the package does not need to be pip-installed.
# ruff: noqa  (PyInstaller injects Analysis, PYZ, EXE, SPECPATH)

import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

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
    name="renode-web-ui",
    console=True,  # keeps the window that shows the URL and lets the user stop the server
    icon=None,
)
