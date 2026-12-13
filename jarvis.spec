# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for JARVIS — one-file Windows executable.

Build with (from the project root, inside the venv):

    .venv\\Scripts\\python.exe -m PyInstaller jarvis.spec --noconfirm

Output: dist\\JARVIS.exe (a single portable file).

The tools layer imports several Windows-only libraries lazily
(``pycaw``, ``screen_brightness_control``, ``pywinauto``, ``pyautogui``),
so PyInstaller's static analysis cannot see them — they are listed in
``hiddenimports`` below.
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

APP_NAME = "JARVIS"
ICON = "assets/jarvis.ico"

datas = collect_data_files("customtkinter")  # themes, fonts, icons
datas += [(ICON, "assets")]

hiddenimports = [
    # --- lazily imported by core/tools (invisible to static analysis) ---
    "pycaw",
    "screen_brightness_control",
    "pywinauto",
    "pyautogui",
    # --- pywin32 / WMI (needed by screen_brightness_control) ---
    "pythoncom",
    "pywintypes",
    "win32api",
    "win32con",
    "win32gui",
    "win32com",
    "win32com.client",
    "wmi",
    # --- comtypes runtime-generated modules (pycaw / pywinauto) ---
    "comtypes",
    "comtypes.client",
]
hiddenimports += collect_submodules("pycaw")
hiddenimports += collect_submodules("screen_brightness_control")
hiddenimports += collect_submodules("pywinauto")
hiddenimports += collect_submodules("comtypes")
hiddenimports += collect_submodules("google.generativeai")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # test / packaging tooling never imported by the app
        "pytest",
        "_pytest",
        "setuptools",
        "pip",
        "IPython",
        # heavy optional libraries JARVIS does not use
        "matplotlib",
        "numpy",
        "pandas",
        "scipy",
        "torch",
        "cv2",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)
