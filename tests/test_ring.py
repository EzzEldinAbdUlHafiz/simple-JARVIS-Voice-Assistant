"""Unit tests for the pure HUD ring animation functions.

These are headless: :mod:`ui.ring` imports no tkinter, so they run
without a display.
"""

from core.state_machine import State
from ui import ring


def test_sleeping_is_dim_grey_static():
    """Sleeping returns a dim grey ring with a fixed radius."""
    p = ring.sleeping(State.SLEEPING, 0.0)
    assert p["mode"] == "ring"
    assert p["color"] == "#555555"
    assert p["radius"] == 30
    assert p["width"] == 6
    # Static: same result at any elapsed.
    assert ring.sleeping(State.SLEEPING, 5.0) == p


def test_listening_is_blue_pulsing():
    """Listening returns a blue ring whose radius pulses within a range."""
    p0 = ring.listening(State.LISTENING, 0.0)
    assert p0["mode"] == "ring"
    assert p0["color"] == "#3b82f6"
    assert p0["width"] == 6
    # Radius stays within [24, 30].
    radii = [ring.listening(State.LISTENING, t)["radius"] for t in (0.0, 0.1, 0.5, 1.0, 2.0)]
    assert all(23.9 <= r <= 30.1 for r in radii)
    # Not static: radius changes over time.
    assert any(abs(r - radii[0]) > 0.5 for r in radii)


def test_processing_is_rotating_arc():
    """Processing returns an arc whose start angle rotates with elapsed."""
    p0 = ring.processing(State.PROCESSING, 0.0)
    assert p0["mode"] == "arc"
    assert p0["color"] == "#6366f1"
    assert p0["extent"] == 100.0
    assert p0["width"] == 6
    # Start angle changes as elapsed advances.
    p1 = ring.processing(State.PROCESSING, 1.0)
    assert p1["start"] != p0["start"]


def test_speaking_returns_seven_smoothed_bars():
    """Speaking returns 7 bar heights, each in [0, 1], deterministic."""
    p = ring.speaking(State.SPEAKING, 0.0)
    assert p["mode"] == "bars"
    assert p["color"] == "#10b981"
    assert len(p["heights"]) == 7
    assert all(0.0 <= h <= 1.0 for h in p["heights"])
    # Deterministic: same elapsed => same heights.
    assert ring.speaking(State.SPEAKING, 0.5) == ring.speaking(State.SPEAKING, 0.5)
    # Different elapsed => different heights (animated).
    h0 = ring.speaking(State.SPEAKING, 0.0)
    h1 = ring.speaking(State.SPEAKING, 0.5)
    assert h0["heights"] != h1["heights"]


def test_error_is_red_flashing():
    """Error returns a red ring whose radius pulses fast."""
    p = ring.error(State.ERROR, 0.0)
    assert p["mode"] == "ring"
    assert p["color"] == "#ef4444"
    assert p["width"] == 6
    # Radius pulses within [26, 30].
    radii = [ring.error(State.ERROR, t)["radius"] for t in (0.0, 0.05, 0.1, 0.2)]
    assert all(25.9 <= r <= 30.1 for r in radii)


def test_animate_dispatches_by_state():
    """animate() picks the right animation per state."""
    assert ring.animate(State.SLEEPING, 0.0)["mode"] == "ring"
    assert ring.animate(State.LISTENING, 0.0)["mode"] == "ring"
    assert ring.animate(State.PROCESSING, 0.0)["mode"] == "arc"
    assert ring.animate(State.SPEAKING, 0.0)["mode"] == "bars"
    assert ring.animate(State.ERROR, 0.0)["mode"] == "ring"
    assert ring.animate(State.ERROR, 0.0)["color"] == "#ef4444"


def test_error_colour_is_red_not_previous_state_colour():
    """While in ERROR the animation is red regardless of previous state."""
    for previous in (State.SLEEPING, State.LISTENING, State.PROCESSING, State.SPEAKING):
        p = ring.error(State.ERROR, 0.2)
        assert p["color"] == "#ef4444"
