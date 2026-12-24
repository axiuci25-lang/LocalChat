@echo off
setlocal
cd /d "%~dp0"

rem ------------------------------------------------------------
rem  LocalChat one-click build  ->  dist\LocalChat.exe
rem  Requires: Python 3.10+  and  pip install pyinstaller
rem ------------------------------------------------------------

set "PY=C:\Program Files\Python313\python.exe"
if not exist "%PY%" set "PY=python"

rem This machine disables Python user-site, so add the user site-packages manually.
set "USER_SITE=%APPDATA%\Python\Python313\site-packages"
if exist "%USER_SITE%" set "PYTHONPATH=%USER_SITE%;%PYTHONPATH%"

echo [1/2] Building LocalChat.exe ...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name LocalChat ^
  --icon "assets\localchat.ico" ^
  --add-data "templates;templates" ^
  --add-data "assets;assets" ^
  local_chat.py
if errorlevel 1 (
  echo.
  echo Build failed. Run:  pip install pyinstaller
  pause
  exit /b 1
)

echo [2/2] Done: dist\LocalChat.exe
pause
exit /b 0