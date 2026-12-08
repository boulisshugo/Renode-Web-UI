@echo off
rem Build the Windows executable: double-click this file, or run it in a terminal.
rem   build.bat                                   -> dist\renode-web-ui.exe and a zip for users
rem   build.bat -Proxy http://proxy.company.com:8080
rem   build.bat -Clean
rem Needs Python 3.10+ on PATH and internet access to PyPI (directly or through a proxy;
rem PIP_PROXY / HTTPS_PROXY / pip.ini work too). See docs\BUILDING.md.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build_windows.ps1 %*
if errorlevel 1 (
    echo.
    echo Build FAILED. Read the error above; docs\BUILDING.md has a troubleshooting table.
) else (
    echo.
    echo Build OK: dist\renode-web-ui.exe
)
pause
