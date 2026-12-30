@echo off
cd /d "%~dp0"
setlocal
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -B -X utf8 server.py --final
if errorlevel 1 pause
