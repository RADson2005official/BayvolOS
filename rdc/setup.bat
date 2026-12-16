@echo off
echo Starting Stockpile Volume Measurement System setup...
cd /d "%~dp0"

set "VENV_DIR=%~dp0..\.venv-313"

:: Check for Python installation
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10 or higher (Python 3.13 recommended) and add it to PATH.
    pause
    exit /b 1
)

:: Create virtual environment if missing
if not exist "%VENV_DIR%\Scripts\activate.bat" (
    echo [INFO] Creating virtual environment at "%VENV_DIR%"...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

:: Activate virtual environment
echo [INFO] Activating virtual environment...
call "%VENV_DIR%\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment.
    pause
    exit /b 1
)

:: Install dependencies
echo [INFO] Upgrading pip and installing dependencies...
python -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip.
    pause
    exit /b 1
)

if exist "requirements-prod.txt" (
    pip install -r requirements-prod.txt
) else (
    pip install -r requirements.txt
)
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

:: Create working directories
echo [INFO] Ensuring working directories exist...
if not exist "data\input_images" mkdir "data\input_images"
if not exist "data\output" mkdir "data\output"
if not exist "media\pile_images" mkdir "media\pile_images"
if not exist "media\results" mkdir "media\results"

echo.
echo [SUCCESS] Setup complete!
echo.
echo To start the Flask + Waitress web server:
echo   run.bat
echo Then open: http://localhost:5000
pause
