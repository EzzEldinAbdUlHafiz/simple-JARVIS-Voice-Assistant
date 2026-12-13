@echo off
:: Activate the virtual environment and start JARVIS
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found. Run: python -m venv .venv
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
python main.py %*
