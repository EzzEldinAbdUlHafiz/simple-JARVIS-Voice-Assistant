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
import re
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
        # launching a duplicate. connect_window() matches case-insensitively
        # (pywinauto's title_re is case-sensitive).
        existing = connect_window(name, timeout=2.0)
        if existing is not None:
            try:
                existing.top_window().set_focus()
                log.info("Focused existing window: %s", name)
                return f"{name} is already open — brought it to the front."
            except Exception:
                log.warning("Could not focus %s", name, exc_info=True)
                return (
                    f"{name} is already open, but I couldn't bring it "
                    "to the front."
                )

        subprocess.Popen([executable])
        log.info("Opened app: %s -> %s", name, executable)
        return f"Opened {name}."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to open %s", name)
        return f"Error: could not open {name} ({exc})."


def connect_window(app_name: str, timeout: float = 3.0):
    """Connect to a top-level window matching ``app_name`` (case-insensitive).

    pywinauto's ``title_re`` is case-sensitive, so a lowercase friendly name
    like "notepad" never matched the real window title "Untitled - Notepad".
    This helper matches case-insensitively against the window title and the
    window class name (classic Notepad's class is "Notepad"), then falls back
    to a process-path match.

    Returns a connected pywinauto Application wrapper, or None if no window
    was found. Never raises.
    """
    try:
        from pywinauto import Application  # imported lazily to keep module light
    except Exception:  # pragma: no cover - pywinauto is a dependency
        return None

    key = app_name.strip().lower()
    # Word-boundary match avoids false positives ("password" matching "word").
    pattern = rf"(?i).*\b{re.escape(key)}\b.*"

    err_buffer = io.StringIO()
    for attempt in (
        lambda: Application(backend="uia").connect(title_re=pattern, timeout=timeout),
        lambda: Application(backend="uia").connect(class_name_re=pattern, timeout=timeout),
        lambda: Application(backend="uia").connect(path=key + ".exe", timeout=timeout),
    ):
        try:
            with contextlib.redirect_stderr(err_buffer):
                return attempt()
        except Exception:
            continue  # try the next connection method

    return None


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

    app = connect_window(name, timeout=3.0)
    if app is None:
        log.warning("Could not close %s — no matching window found.", name)
        return f"Error: could not close {name} (no matching window)."

    try:
        app.kill()
        log.info("Closed app: %s", name)
        return f"Closed {name}."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to close %s", name)
        return f"Error: could not close {name} ({exc})."


def is_app_running(name: str) -> bool:
    """Check if a window matching the given app name is currently open.

    Uses :func:`connect_window` (case-insensitive title/class matching).
    Returns True if found, False otherwise. Never raises.
    """
    return connect_window(name, timeout=2.0) is not None

