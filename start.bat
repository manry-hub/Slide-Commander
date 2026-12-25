@echo off
setlocal
cd /d "%~dp0"

chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    echo [SlideCommander] Virtual environment not found at:
    echo   "%VENV_PY%"
    echo.
    echo Run setup first:
    echo   uv venv .venv --python 3.14
    echo   uv pip install --python .venv\Scripts\python.exe -r requirements.txt
    echo.
    pause
    exit /b 1
)

title SlideCommander
"%VENV_PY%" "%~dp0main.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [SlideCommander] Exited with code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
