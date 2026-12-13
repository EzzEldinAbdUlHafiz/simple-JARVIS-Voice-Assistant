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
