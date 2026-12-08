# Build dist\renode-web-ui.exe and a zip to hand to users.
# Easiest: double-click build.bat in the repository root. Or, in PowerShell:
#   .\packaging\build_windows.ps1
#   .\packaging\build_windows.ps1 -Proxy http://proxy.company.com:8080
#   .\packaging\build_windows.ps1 -Clean           # start from a fresh build folder
# If scripts are blocked:  powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
# PIP_PROXY / HTTPS_PROXY / pip.ini are honoured too (see docs\BUILDING.md).
param([string]$Proxy = "", [switch]$Clean)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)   # repository root

function Run([string]$what) {
    # PowerShell does not stop on a failing program by itself: check its exit code
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" }
}

$pipArgs = @()
if ($Proxy) { $pipArgs += @("--proxy", $Proxy) }

if ($Clean) { Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue }

if (-not (Test-Path .venv\Scripts\python.exe)) {
    Write-Host "Creating .venv ..."
    python -m venv .venv; Run "Creating the virtual environment (is Python 3.10+ on PATH?)"
}
.\.venv\Scripts\python -c "import sys; sys.exit(sys.version_info < (3, 10))"; Run "Python 3.10 or newer is required; this check"
.\.venv\Scripts\python -m pip install @pipArgs --upgrade pip; Run "pip upgrade"
.\.venv\Scripts\python -m pip install @pipArgs -r requirements-package.txt; Run "Installing requirements-package.txt"

.\.venv\Scripts\python -m PyInstaller --noconfirm packaging\renode-web-ui.spec; Run "PyInstaller"
.\.venv\Scripts\python packaging\make_release.py; Run "Packaging the release"

Write-Host ""
Write-Host "Done:"
Write-Host "  dist\renode-web-ui.exe            the application (one file)"
Write-Host "  dist\renode-web-ui-*-windows.zip  the exe + user guide + example configuration, to give to users"
