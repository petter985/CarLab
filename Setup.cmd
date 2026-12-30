@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
".venv\Scripts\python.exe" -B -X utf8 desktop.py --check || goto failed
echo Setup OK. Open Start.cmd to run CarLab.
pause
exit /b 0
:failed
echo Setup failed. Check Python, network and pip output above.
pause
exit /b 1
