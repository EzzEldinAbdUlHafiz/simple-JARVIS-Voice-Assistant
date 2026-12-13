"""Application launch / close tools.

Handlers are called by the executor with ``arguments: dict`` and must return
a ``str`` result. They never raise — failures are reported as result strings
so the executor can convert them into spoken/on-screen messages.
"""

from __future__ import annotations

import contextlib
import io
import logging
import os
import shutil
import subprocess

log = logging.getLogger(__name__)

# Friendly name -> executable. Windows resolves most of these via PATH or
# the App Execution Aliases, but we keep explicit names for reliability.
APP_EXECUTABLES = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "word": "WINWORD.EXE",
    "microsoft word": "WINWORD.EXE",
    "notepad": "notepad.exe",
    "calculator": "Calculator.exe",
    "calc": "calc.exe",
    "spotify": "Spotify.exe",
}

# Common install directories checked when an executable is not on PATH.
_COMMON_DIRS = [
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application"),
    os.path.expandvars(r"%ProgramFiles%\Microsoft Office\root\Office16"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft Office\root\Office16"),
    os.path.expandvars(r"%LocalAppData%\Programs\Microsoft Office\root\Office16"),
    os.path.expandvars(r"%LocalAppData%\Programs\Spotify"),
]


def _resolve_executable(friendly_name: str) -> str | None:
    """Return an executable path for a friendly name, or None if not found.

    Uses ``shutil.which`` (PATH + App Execution Aliases) first, then falls
    back to checking common install directories. Only returns a path when
    the executable file can actually be located — never claims success for
    an app that won't launch.
    """
    key = friendly_name.strip().lower()
    exe = APP_EXECUTABLES.get(key, friendly_name)

    # 1. Try PATH / App Execution Aliases.
    found = shutil.which(exe)
    if found:
        return found

    # 2. Check common install directories for a direct file match.
    for directory in _COMMON_DIRS:
        candidate = os.path.join(directory, exe)
        if os.path.isfile(candidate):
            return candidate

    return None


def open_app(arguments: dict) -> str:
    """Launch an application by friendly name.

    Expected arguments: {"name": "chrome" | "word" | "notepad" | ...}
    Returns a status string describing success or failure.
    """
    name = arguments.get("name", "")
    if not name:
        return "Refused: no app name provided."

    executable = _resolve_executable(name)
    if executable is None:
        return f"Error: could not find '{name}' on this PC."

    try:
        # If the app is already running, focus its existing window instead of
        # launching a duplicate. Works for Notepad, Chrome, Calculator, etc.
        try:
            from pywinauto import Application  # imported lazily

            err_buffer = io.StringIO()
            with contextlib.redirect_stderr(err_buffer):
                app = Application(backend="uia").connect(title_re=f".*{name}.*", timeout=2)
            app.top_window().set_focus()
            log.info("Focused existing window: %s", name)
            return f"{name} is already open — brought it to the front."
        except Exception:
            pass  # Not running yet; fall through to launch.

        subprocess.Popen([executable])
        log.info("Opened app: %s -> %s", name, executable)
        return f"Opened {name}."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to open %s", name)
        return f"Error: could not open {name} ({exc})."


def close_app(arguments: dict) -> str:
    """Close an application politely via pywinauto where possible.

    Expected arguments: {"name": "notepad" | "chrome" | ...}
    Returns a status string. This is a confirm-tier tool.

    pywinauto prints noisy tracebacks to stderr when it can't find a
    window; those are suppressed so the caller always gets a clean string.
    """
    name = arguments.get("name", "")
    if not name:
        return "Refused: no app name provided."

    try:
        from pywinauto import Application  # imported lazily to keep module light
    except Exception as exc:  # pragma: no cover - pywinauto is a dependency
        return f"Error: pywinauto unavailable ({exc})."

    # pywinauto retries internally and prints tracebacks on each failure;
    # suppress stderr so the caller only sees the final result string.
    err_buffer = io.StringIO()
    for attempt in (
        lambda: Application(backend="uia").connect(path=name + ".exe"),
        lambda: Application(backend="uia").connect(title_re=f".*{name}.*", timeout=2),
    ):
        try:
            with contextlib.redirect_stderr(err_buffer):
                app = attempt()
            app.kill()
            log.info("Closed app: %s", name)
            return f"Closed {name}."
        except Exception:
            continue  # try the next connection method

    log.warning("Could not close %s — no matching window found.", name)
    return f"Error: could not close {name} (no matching window)."


def is_app_running(name: str) -> bool:
    """Check if a window matching the given app name is currently open.

    Uses pywinauto to search for a window whose title contains the
    friendly name (case-insensitive). Returns True if found, False
    otherwise. Never raises.
    """
    import contextlib
    import io

    try:
        from pywinauto import Application  # imported lazily
    except Exception:  # pragma: no cover - pywinauto is a dependency
        return False

    err_buffer = io.StringIO()
    try:
        with contextlib.redirect_stderr(err_buffer):
            app = Application(backend="uia").connect(
                title_re=f".*{name}.*", timeout=2
            )
        # If we got here, a matching window exists.
        return True
    except Exception:
        return False

