@echo off
:: Build dist\JARVIS.exe — a single portable Windows executable.
:: Run from the project root. Requires the .venv with runtime deps installed.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [build] Virtual environment not found in this folder.
    echo Create it first:  py -3.12 -m venv .venv
    echo Then install:     .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [build] Installing the build tool...
    ".venv\Scripts\python.exe" -m pip install -r requirements-build.txt --disable-pip-version-check
    if errorlevel 1 (
        echo [build] Failed to install PyInstaller. Check your internet connection.
        pause
        exit /b 1
    )
)

echo [build] Cleaning previous output...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

echo [build] Running PyInstaller...
".venv\Scripts\python.exe" -m PyInstaller jarvis.spec --noconfirm
if errorlevel 1 (
    echo.
    echo [build] FAILED. Scroll up for the PyInstaller error.
    pause
    exit /b 1
)

echo.
if exist "dist\JARVIS.exe" (
    for %%F in ("dist\JARVIS.exe") do echo [build] OK: dist\JARVIS.exe ^(%%~zF bytes^)
) else (
    echo [build] FAILED: dist\JARVIS.exe was not produced.
    pause
    exit /b 1
)
echo.
echo Test it with:  dist\JARVIS.exe --help
pause
exit /b 0
