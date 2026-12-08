@echo off
rem Start Renode Web UI from a source checkout (creates .venv on first run).
cd /d "%~dp0"
if not exist .venv (
    python -m venv .venv || goto :error
    .venv\Scripts\python -m pip install -e . || goto :error
)
.venv\Scripts\python -m renode_web_ui %*
goto :eof
:error
echo Setup failed. Is Python 3.10+ installed and on PATH?
pause
