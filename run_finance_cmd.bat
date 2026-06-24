@echo off
REM Run Django manage.py (or any command) with the project venv Python.
REM Usage: run_finance_cmd.bat manage.py <subcommand> [args...]
REM        run_finance_cmd.bat -m pytest core/tests/...
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo ERROR: venv not found at %PY%
  echo Run: python -m venv .venv  then  .venv\Scripts\pip install -r requirements.txt
  exit /b 1
)
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHON_BASIC_REPL=1"
"%PY%" %*
