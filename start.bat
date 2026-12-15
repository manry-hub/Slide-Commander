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

set "PASS_ARGS="

if "%~1"=="" (
    echo.
    echo ==================================
    echo   SlideCommander Launcher
    echo ==================================
    echo   [1] Voice + Phone Remote ^(default^)
    echo   [2] Phone Remote Only ^(--no-voice^)
    echo   [3] Wake-Word Mode ^(--wake-word^)
    echo ==================================
    choice /c 123 /n /m "Select mode [1-3]: "
    if errorlevel 3 (
        set "PASS_ARGS= --wake-word"
    ) else if errorlevel 2 (
        set "PASS_ARGS= --no-voice"
    ) else (
        set "PASS_ARGS="
    )
    goto launch
)

:parse_args
if "%~1"=="" goto launch
if /i not "%~1"=="--voice" (
    set "PASS_ARGS=%PASS_ARGS% %1"
)
shift
goto parse_args

:launch
title SlideCommander%PASS_ARGS%
"%VENV_PY%" "%~dp0main.py"%PASS_ARGS%
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [SlideCommander] Exited with code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
