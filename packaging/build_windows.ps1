# Build dist\renode-web-ui.exe (a single file; it opens the browser when started).
# Run from the repository root in PowerShell:
#   .\packaging\build_windows.ps1
#   .\packaging\build_windows.ps1 -Proxy http://proxy.company.com:8080
# If scripts are blocked:  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
param([string]$Proxy = "")
$ErrorActionPreference = "Stop"

$pipArgs = @()
if ($Proxy) { $pipArgs += @("--proxy", $Proxy) }

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install @pipArgs --upgrade pip
.\.venv\Scripts\python -m pip install @pipArgs -r requirements-package.txt

.\.venv\Scripts\python -m PyInstaller --noconfirm packaging\renode-web-ui.spec

Write-Host "Built dist\renode-web-ui.exe"
Write-Host "Plugins are not bundled: users add plugin folders in Settings, or pass --plugins DIR."
