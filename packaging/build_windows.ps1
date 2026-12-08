# Build dist\renode-web-ui.exe (a single file; it opens the browser when started).
# Run from the repository root in PowerShell:  .\packaging\build_windows.ps1
$ErrorActionPreference = "Stop"

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[package]"

.\.venv\Scripts\pyinstaller --noconfirm --onefile --name renode-web-ui `
    --collect-data renode_web_ui `
    --collect-submodules uvicorn `
    packaging\launcher.py

Write-Host "Built dist\renode-web-ui.exe"
Write-Host "Plugins are not bundled: users add plugin folders in Settings, or pass --plugins DIR."
