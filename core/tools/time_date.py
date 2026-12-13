"""Time and date tool.

Reads from the system clock and returns a spoken-ready string. Never raises.
"""

from __future__ import annotations

import datetime
import logging

log = logging.getLogger(__name__)


def get_time_date(arguments: dict) -> str:
    """Return the current time and date from the system clock.

    Expected arguments: {} (none).
    Returns a spoken-ready string like
    "The time is 3:30 PM on Sunday, December 13, 2026."
    Never raises.
    """
    try:
        now = datetime.datetime.now()
        time_str = now.strftime("%I:%M %p").lstrip("0")
        date_str = now.strftime("%A, %B %d, %Y")
        return f"The time is {time_str} on {date_str}."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to read system clock")
        return "Error: could not read the system clock."
