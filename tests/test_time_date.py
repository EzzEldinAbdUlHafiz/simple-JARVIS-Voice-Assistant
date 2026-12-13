"""Tests for core/tools/time_date.py — pure system-clock logic."""

import core.tools.time_date as time_date


def test_get_time_date_returns_time_and_date():
    """The result contains both a time and a date."""
    result = time_date.get_time_date({})
    assert isinstance(result, str)
    assert len(result) > 0
    # Should look like "The time is 3:30 PM on Sunday, December 13, 2026."
    assert result.startswith("The time is")
    assert " on " in result


def test_get_time_date_never_raises():
    """Calling with odd arguments never raises."""
    assert time_date.get_time_date({})
    assert time_date.get_time_date({"unused": "ignored"})


def test_get_time_date_handler_is_deterministic_format():
    """Repeated calls within the same minute return a stable format."""
    r1 = time_date.get_time_date({})
    r2 = time_date.get_time_date({})
    assert r1 == r2
