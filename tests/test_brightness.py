"""Tests for core/tools/brightness.py — clamping logic and input validation."""

import core.tools.brightness as brightness


def test_clamp_percentage_bounds():
    """Values outside 0..100 are clamped; valid values pass through."""
    assert brightness._clamp_percentage(0) == 0
    assert brightness._clamp_percentage(33) == 33
    assert brightness._clamp_percentage(100) == 100
    assert brightness._clamp_percentage(-10) == 0
    assert brightness._clamp_percentage(200) == 100


def test_clamp_percentage_non_numeric():
    """Non-numeric values clamp to 0."""
    assert brightness._clamp_percentage(None) == 0
    assert brightness._clamp_percentage("bright") == 0


# ---------------------------------------------------------------------------
# Step 12: unsupported display
# ---------------------------------------------------------------------------

def test_unsupported_display_message(monkeypatch):
    """A display without brightness support speaks a short line, no traceback."""
    import sys
    import types

    fake = types.ModuleType("screen_brightness_control")

    def _boom(*a, **k):
        raise OSError("DDC/CI not supported on this display")

    fake.set_brightness = _boom
    monkeypatch.setitem(sys.modules, "screen_brightness_control", fake)

    result = brightness.set_brightness({"percentage": 50})

    assert result == brightness.config.MSG_BRIGHTNESS_UNSUPPORTED
    assert "DDC" not in result
