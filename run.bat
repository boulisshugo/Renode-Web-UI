@echo off
rem Start Renode Web UI from a source checkout. The first run creates .venv and
rem installs requirements.txt. Behind a proxy, set it first, e.g.:
rem     set PIP_PROXY=http://proxy.company.com:8080
rem (or HTTPS_PROXY, or a pip.ini; see docs\BUILDING.md)
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    python -m venv .venv || goto :error
    .venv\Scripts\python -m pip install -r requirements.txt || goto :error
)
.venv\Scripts\python -m renode_web_ui %*
goto :eof
:error
echo Setup failed. Is Python 3.10+ installed and on PATH? Behind a proxy? See docs\BUILDING.md
if exist .venv\Scripts\python.exe rmdir /s /q .venv
pause
