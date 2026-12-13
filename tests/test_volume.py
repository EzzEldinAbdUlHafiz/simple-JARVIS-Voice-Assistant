"""Tests for core/tools/volume.py — clamping logic and input validation."""

import core.tools.volume as volume


def test_clamp_percentage_bounds():
    """Values outside 0..100 are clamped; valid values pass through."""
    assert volume._clamp_percentage(0) == 0
    assert volume._clamp_percentage(50) == 50
    assert volume._clamp_percentage(100) == 100
    assert volume._clamp_percentage(-5) == 0
    assert volume._clamp_percentage(150) == 100


def test_clamp_percentage_non_numeric():
    """Non-numeric values clamp to 0."""
    assert volume._clamp_percentage(None) == 0
    assert volume._clamp_percentage("not a number") == 0
    assert volume._clamp_percentage([1, 2]) == 0


def test_set_volume_non_numeric_returns_str():
    """set_volume with a non-numeric percentage returns a string (clamps to 0)."""
    result = volume.set_volume({"percentage": "loud"})
    assert isinstance(result, str)


def test_adjust_volume_requires_number():
    """adjust_volume with a non-numeric delta refuses."""
    result = volume.adjust_volume({"delta": "up"})
    assert result.startswith("Refused")
