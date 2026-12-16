@echo off
echo Starting Stockpile Volume Measurement System (Flask + Waitress)...

cd /d "%~dp0"

set "VENV_ACTIVATE=%~dp0..\.venv-313\Scripts\activate.bat"
if not exist "%VENV_ACTIVATE%" (
    echo Error: Python 3.13 virtual environment not found at "%~dp0..\.venv-313"
    echo Please create it or run setup.bat first.
    pause
    exit /b 1
)

call "%VENV_ACTIVATE%"
set "PYTHONPATH=%~dp0;%~dp0cube_reconstruction;%PYTHONPATH%"

echo.
echo ===== Environment Information =====
echo Current directory: %CD%
python -c "import sys; print('Python:', sys.version.split()[0])"
python -c "import importlib.metadata as m, cv2; print('Flask:', m.version('flask'), '| Waitress:', m.version('waitress'), '| OpenCV:', cv2.__version__)"
echo ===================================
echo.
echo Web interface: http://localhost:5000
echo.

python app.py
if errorlevel 1 (
    echo Error: Server exited with an error.
    pause
)
