@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run InstallHome.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" portable_home.py %*
if errorlevel 1 pause
