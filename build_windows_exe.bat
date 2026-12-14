@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_CMD="
where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"
if not defined PYTHON_CMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD (
  echo ERROR: Python 3 was not found.
  echo Install Python 3.10 or newer and enable "Add Python to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PYTHON_CMD% -m venv .venv
  if errorlevel 1 goto :error
)
echo Installing build dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

echo Building Windows application...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --name NaghshchiPro --add-data "templates;templates" --add-data "static;static" --add-data "images;images" --add-data "words.json;." app.py
if errorlevel 1 goto :error

echo.
echo BUILD COMPLETE.
echo Output folder: dist\NaghshchiPro
echo Copy the entire NaghshchiPro folder to another computer.
pause
exit /b 0

:error
echo.
echo BUILD FAILED. Copy the error text and send it for troubleshooting.
pause
exit /b 1
