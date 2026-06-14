@echo off
REM tnv.cmd — newcomer-friendly shim for `python -m tnv ...`.
REM
REM Removes the 35-char `.\venv\Scripts\python.exe -m tnv ` prefix
REM from every operator command. With `bin\` on PATH (added by
REM install.ps1), an operator can type:
REM
REM     tnv wizard customer
REM     tnv detect <site_dir>
REM     tnv audit-dashboard query --tenant acme
REM
REM instead of:
REM
REM     .\venv\Scripts\python.exe -m tnv wizard customer
REM
REM Bare `tnv` (no args) routes to the categorized interactive
REM picker (Setup / Run / Deliver / Status) per `tnv/_top_launcher.py`.
REM
REM Resolves the venv python relative to this script's location so
REM it works regardless of the operator's current directory.
REM
REM Use `tnv-shim.cmd --version` style arguments are passed through
REM verbatim via `%*`.
REM
REM See docs/operator/daily-workflow.md for the full inspection
REM walkthrough; see docs/operator/migration.md for the operator-
REM surface map (PS1 / per-module / launcher / GUI).

setlocal

set "SCRIPT_DIR=%~dp0"
set "REPO_ROOT=%SCRIPT_DIR%.."
set "TNV_PYTHON=%REPO_ROOT%\venv\Scripts\python.exe"

if not exist "%TNV_PYTHON%" (
    echo tnv: venv not found at "%TNV_PYTHON%". Run .\install.ps1 first.
    exit /b 1
)

"%TNV_PYTHON%" -m tnv %*
exit /b %ERRORLEVEL%
