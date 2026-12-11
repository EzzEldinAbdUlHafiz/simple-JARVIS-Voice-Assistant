@echo off
:: Run all JARVIS unit tests
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found. Run: python -m venv .venv
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
echo Running all JARVIS unit tests...
python -m pytest -q
if %errorlevel% neq 0 (
    echo.
    echo TESTS FAILED.
    pause
    exit /b 1
)
echo.
echo ALL TESTS PASSED.
pause
