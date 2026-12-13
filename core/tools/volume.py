"""Volume control tools using pycaw (Windows Core Audio).

Handlers are called by the executor with ``arguments: dict`` and must return
a ``str`` result. They never raise.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

# Lazily imported so importing this module never fails on a machine without
# audio endpoints; errors surface inside the handler instead.
def _get_volume_interface():
    """Return the master volume endpoint (IAudioEndpointVolume).

    pycaw's AudioUtilities.GetSpeakers() returns an AudioDevice wrapper;
    its EndpointVolume property exposes the IAudioEndpointVolume interface.
    """
    from pycaw.pycaw import AudioUtilities

    devices = AudioUtilities.GetSpeakers()
    return devices.EndpointVolume


def _clamp_percentage(value) -> int:
    """Clamp an int-like value to 0..100."""
    try:
        pct = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, pct))


def set_volume(arguments: dict) -> str:
    """Set the master volume to an exact percentage.

    Expected arguments: {"percentage": 0..100}
    Values outside 0..100 are clamped. Returns a status string.
    """
    percentage = _clamp_percentage(arguments.get("percentage", 0))
    try:
        volume = _get_volume_interface()
        volume.SetMasterVolumeLevelScalar(percentage / 100.0, None)
        log.info("Set volume to %d%%", percentage)
        return f"Volume set to {percentage} percent."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to set volume")
        return f"Error: could not set volume ({exc})."


def adjust_volume(arguments: dict) -> str:
    """Adjust the master volume by a relative delta.

    Expected arguments: {"delta": int} (positive = louder, negative = quieter).
    The result is clamped to 0..100. Returns a status string.
    """
    try:
        delta = int(arguments.get("delta", 0))
    except (TypeError, ValueError):
        return "Refused: delta must be a number."

    try:
        volume = _get_volume_interface()
        current = volume.GetMasterVolumeLevelScalar()  # 0.0 .. 1.0
        target = max(0.0, min(1.0, current + delta / 100.0))
        volume.SetMasterVolumeLevelScalar(target, None)
        percent = int(round(target * 100))
        log.info("Adjusted volume by %d -> %d%%", delta, percent)
        return f"Volume adjusted to {percent} percent."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to adjust volume")
        return f"Error: could not adjust volume ({exc})."
