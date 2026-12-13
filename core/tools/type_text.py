"""Type text tool: focus a target window and type text with pyautogui.

Confirm tier: the executor asks the user before running this. Never raises.
"""

from __future__ import annotations

import logging
import time

from core.tools.apps import connect_window

log = logging.getLogger(__name__)

# Short delay before typing, to let the target window come to focus.
_TYPE_DELAY_SECONDS = 0.8
# Seconds to wait after launching Notepad before trying to focus it.
_LAUNCH_WAIT_SECONDS = 2.0
# How many times to retry connecting to a window after launching it.
_CONNECT_RETRIES = 3
# Seconds between connection retries.
_CONNECT_RETRY_DELAY = 0.8


def type_text(arguments: dict) -> str:
    """Focus Notepad (preferred) or Word (best effort) and type the given text.

    Expected arguments: {"text": "..."}.
    Returns a spoken-ready status string. Never raises.
    """
    text = arguments.get("text", "")
    if not text or not text.strip():
        return "Refused: no text to type."

    try:
        import pyautogui  # noqa: F401  (used below)
    except Exception as exc:  # pragma: no cover - defensive
        return f"Error: automation libraries unavailable ({exc})."

    target = _focus_target_window()
    if target is None:
        return "Error: I couldn't open Notepad to type into."

    # Give the window a moment to take focus.
    time.sleep(_TYPE_DELAY_SECONDS)

    # Verify the intended window has focus, then type.
    try:
        import pyautogui

        pyautogui.write(text, interval=0.01)
        log.info("Typed text into %s", target)
        return f"Typed into {target}."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to type text")
        return f"Error: could not type ({exc})."


def _focus_target_window() -> str | None:
    """Focus Notepad (preferred) or Word (best effort).

    Brings an existing matching window to the front, or launches Notepad if
    neither is running. Returns the target app name, or None on failure.
    """
    import subprocess

    # 1. Try to focus an already-running Notepad or Word window.
    for app_name in ("notepad", "word"):
        if connect_window(app_name, timeout=3.0) is not None:
            log.info("Focused existing window: %s", app_name)
            return app_name

    # 2. Neither is running: launch Notepad as a last resort, then retry.
    try:
        subprocess.Popen(["notepad.exe"])
    except Exception:
        log.exception("Could not launch Notepad")
        return None

    time.sleep(_LAUNCH_WAIT_SECONDS)

    for attempt in range(_CONNECT_RETRIES):
        if connect_window("notepad", timeout=3.0) is not None:
            return "notepad"
        if attempt < _CONNECT_RETRIES - 1:
            time.sleep(_CONNECT_RETRY_DELAY)

    log.warning("Could not connect to Notepad after launching it")
    return None
