@echo off
echo Starting Stockpile Volume Measurement System GUI...

cd /d "%~dp0"

set VENV_FOUND=0

if exist "..\.venv-313\Scripts\activate.bat" (
    call "..\.venv-313\Scripts\activate.bat"
    set VENV_FOUND=1
    goto :start
)

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
    set VENV_FOUND=1
    goto :start
)

if exist "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
    set VENV_FOUND=1
    goto :start
)

:start
if %VENV_FOUND%==0 (
    echo Warning: No virtual environment found. Using system Python.
)

python gui_app.py
if errorlevel 1 (
    echo Error: GUI application exited with an error.
    pause
)
