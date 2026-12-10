"""Pure animation functions for the HUD state ring.

Each function is a pure function of ``(state, elapsed_seconds)`` that
returns drawing parameters. No tkinter calls happen here, so the
functions are unit-testable and run headless (no display required).

The HUD's :meth:`ui.hud.HUD._draw_ring` interprets the returned dict and
updates the canvas items. Colours come from :mod:`config` so there is a
single source of truth.
"""

import math

import config
from core.state_machine import State

# ---------------------------------------------------------------------------
# Ring geometry (matches the HUD layout in config.py / hud.py)
# ---------------------------------------------------------------------------

RING_SIZE = config.HUD_RING_SIZE          # canvas size, px
RING_CENTER = RING_SIZE / 2
RING_MAX_RADIUS = 30                      # outer radius of the ring (px)
RING_WIDTH = 6                            # ring line width (px)

# Bar settings for the speaking animation.
BAR_COUNT = 7
BAR_MAX_HEIGHT = 44                       # px, tallest bar
BAR_WIDTH = 6
BAR_GAP = 4


def _pulse(elapsed: float, hz: float = 2.0) -> float:
    """Return a sine pulse in range ``[0, 1]`` at ``hz`` cycles per second."""
    return 0.5 + 0.5 * math.sin(elapsed * 2.0 * math.pi * hz)


def sleeping(state: State, elapsed: float) -> dict:
    """Dim grey, static ring."""
    return {
        "mode": "ring",
        "color": config.HUD_COLOR_SLEEPING,
        "radius": RING_MAX_RADIUS,
        "width": RING_WIDTH,
    }


def listening(state: State, elapsed: float) -> dict:
    """Blue ring with a sine-pulsed radius (glow effect)."""
    radius = RING_MAX_RADIUS - 6 + 6 * _pulse(elapsed, 2.5)
    return {
        "mode": "ring",
        "color": config.HUD_COLOR_LISTENING,
        "radius": radius,
        "width": RING_WIDTH,
    }


def processing(state: State, elapsed: float) -> dict:
    """Indigo rotating arc ("thinking" spinner)."""
    start = (elapsed * 360.0 * 1.5) % 360.0
    return {
        "mode": "arc",
        "color": config.HUD_COLOR_PROCESSING,
        "start": start,
        "extent": 100.0,
        "width": RING_WIDTH,
        "radius": RING_MAX_RADIUS,
    }


def speaking(state: State, elapsed: float) -> dict:
    """Green bars with randomised, smoothed heights (simulated audio).

    No real audio level is available from pyttsx3, so each bar oscillates
    at its own frequency and phase. The result is deterministic for a given
    ``elapsed`` value, which keeps it unit-testable.
    """
    heights = []
    for i in range(BAR_COUNT):
        freq = 3.0 + i * 0.7
        phase = i * 1.3
        h = 0.35 + 0.65 * max(0.0, math.sin(elapsed * freq + phase))
        heights.append(h)
    return {
        "mode": "bars",
        "color": config.HUD_COLOR_SPEAKING,
        "heights": heights,
    }


def error(state: State, elapsed: float) -> dict:
    """Red flashing ring while in the ERROR state.

    Pulses fast so the error is visually obvious. The HUD decides how long
    to stay in this mode based on the state machine's restore event, not a
    local timer, so there is no timer drift.
    """
    radius = RING_MAX_RADIUS - 4 + 4 * _pulse(elapsed, 8.0)
    return {
        "mode": "ring",
        "color": config.HUD_COLOR_ERROR,
        "radius": radius,
        "width": RING_WIDTH,
    }


def animate(state: State, elapsed: float) -> dict:
    """Dispatch to the right animation function for ``state``."""
    if state == State.SLEEPING:
        return sleeping(state, elapsed)
    if state == State.LISTENING:
        return listening(state, elapsed)
    if state == State.PROCESSING:
        return processing(state, elapsed)
    if state == State.SPEAKING:
        return speaking(state, elapsed)
    if state == State.ERROR:
        return error(state, elapsed)
    # Fallback: treat unknown states as sleeping.
    return sleeping(state, elapsed)
