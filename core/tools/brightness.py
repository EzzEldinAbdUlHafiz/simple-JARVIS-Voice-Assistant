"""Screen brightness tool using screen-brightness-control.

Handler is called by the executor with ``arguments: dict`` and must return
a ``str`` result. It never raises.
"""

from __future__ import annotations

import logging

import config

log = logging.getLogger(__name__)


def _clamp_percentage(value) -> int:
    """Clamp an int-like value to 0..100."""
    try:
        pct = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, pct))


def set_brightness(arguments: dict) -> str:
    """Set the display brightness to a percentage.

    Expected arguments: {"percentage": 0..100}
    Values outside 0..100 are clamped. If the display does not support
    brightness control, a graceful message is returned.
    """
    percentage = _clamp_percentage(arguments.get("percentage", 0))
    try:
        import screen_brightness_control as sbc
    except Exception as exc:  # pragma: no cover - dependency missing
        log.warning("Brightness control unavailable: %s", exc)
        return config.MSG_BRIGHTNESS_UNSUPPORTED

    try:
        sbc.set_brightness(percentage)
        log.info("Set brightness to %d%%", percentage)
        return f"Brightness set to {percentage} percent."
    except Exception:  # pragma: no cover - hardware may not support it
        log.exception("Failed to set brightness")
        return config.MSG_BRIGHTNESS_UNSUPPORTED
