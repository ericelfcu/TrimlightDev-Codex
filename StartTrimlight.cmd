@echo off
setlocal
cd /d "%~dp0" || goto failed
if not exist ".venv\Scripts\python.exe" (
  echo Missing application Python environment. Complete the Live Household installation.
  goto failed
)
".venv\Scripts\python.exe" -E -s -B -m v2.desktop
if errorlevel 1 goto failed
exit /b 0
:failed
echo Trimlight could not start. Check the message above.
pause
exit /b 1
