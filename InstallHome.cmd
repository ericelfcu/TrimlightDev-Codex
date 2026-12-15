@echo off
setlocal
cd /d "%~dp0"
echo Installing Trimlight Home for this folder using Python 3.13
py -3.13 -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install -r requirements-companion.txt || goto failed
echo Installation complete. Open TrimlightHome.cmd to start.
pause
exit /b 0
:failed
echo Check that Python 3.13 and the Python launcher are installed and that you have Internet access.
pause
exit /b 1
