@echo off
:: Start JARVIS from the project's virtual environment.
:: No manual activation is needed; run.bat uses the venv interpreter directly.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [JARVIS] Virtual environment not found in this folder.
    echo.
    echo Create it once, then install the pinned dependencies:
    echo     py -3.12 -m venv .venv
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    echo See README.md for details.
    echo.
    pause
    exit /b 1
)

:: Fail early with a readable message instead of an import traceback
:: that disappears when the window closes.
".venv\Scripts\python.exe" -c "import speech_recognition, pyaudio, pyttsx3, keyboard, customtkinter, keyring, google.generativeai" >nul 2>&1
if errorlevel 1 (
    echo [JARVIS] Dependencies are missing or broken.
    echo.
    echo Repair the virtual environment with:
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    echo See README.md, Troubleshooting, if PyAudio will not install.
    echo.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" main.py %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [JARVIS] exited with error code %EXIT_CODE%.
    echo Run from a terminal to see the full message, or check the log at
    echo %%APPDATA%%\Jarvis\commands.jsonl.
    echo.
    pause
)

exit /b %EXIT_CODE%
