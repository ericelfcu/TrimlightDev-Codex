@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Install the virtual environment first. See CONTROL_CENTER.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" control_center.py
if errorlevel 1 pause
