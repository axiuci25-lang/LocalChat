@echo off
rem LocalChat launcher (uses pythonw so no console window stays open)
cd /d "%~dp0"
set "PYW=pythonw"
if exist "C:\Program Files\Python313\pythonw.exe" set "PYW=C:\Program Files\Python313\pythonw.exe"
if not exist "%~dp0local_chat.py" (
  echo local_chat.py not found next to this bat file.
  pause
  exit /b 1
)
start "" "%PYW%" "%~dp0local_chat.py"
exit /b 0