"""Media control tool: play, pause, next, previous via media key presses.

Uses pyautogui media keys. Never raises.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

# Friendly action -> pyautogui media key name.
_MEDIA_KEYS = {
    "play": "playpause",
    "pause": "playpause",
    "next": "nexttrack",
    "previous": "prevtrack",
}


def media_control(arguments: dict) -> str:
    """Send a media key press.

    Expected arguments: {"action": "play" | "pause" | "next" | "previous"}.
    Returns a spoken-ready status string. Never raises.
    """
    action = arguments.get("action", "")
    if not action:
        return "Refused: no media action provided."

    key = _MEDIA_KEYS.get(action.strip().lower())
    if key is None:
        return f"Refused: unknown media action '{action}'."

    try:
        import pyautogui

        pyautogui.press(key)
        log.info("Media control: %s -> %s", action, key)
        return f"{action} pressed."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to press media key")
        return f"Error: media control failed ({exc})."
