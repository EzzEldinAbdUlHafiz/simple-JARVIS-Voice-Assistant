@echo off
:: Run all JARVIS unit tests from the project's virtual environment.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found in this folder.
    echo Create it once, then install dependencies:
    echo     py -3.12 -m venv .venv
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo Running all JARVIS unit tests...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 (
    echo.
    echo TESTS FAILED.
    pause
    exit /b 1
)

echo.
echo ALL TESTS PASSED.
pause
