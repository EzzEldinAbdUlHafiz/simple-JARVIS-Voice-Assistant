"""Tests for core/tools/timers.py — TimerManager registration, cancelling, firing."""

import time

import core.tools.timers as timers
from core.tools.timers import timer_manager


def _reset():
    """Clear singleton state between tests so ids start at 1."""
    with timer_manager._lock:
        timer_manager._timers.clear()
        timer_manager._next_id = 1


def test_set_timer_returns_confirmation():
    _reset()
    result = timer_manager.set_timer(5)
    assert "Timer set for 5 minutes" in result
    assert "id 1" in result


def test_set_timer_requires_positive_minutes():
    _reset()
    assert timer_manager.set_timer(0).startswith("Refused")
    assert timer_manager.set_timer(-1).startswith("Refused")
    assert timer_manager.set_timer(None).startswith("Refused")
    assert timer_manager.set_timer("not a number").startswith("Refused")


def test_set_reminder_requires_message():
    _reset()
    assert timer_manager.set_reminder(5, "").startswith("Refused")
    assert timer_manager.set_reminder(5, None).startswith("Refused")
    result = timer_manager.set_reminder(5, "take pills")
    assert "take pills" in result
    assert "id 1" in result


def test_set_reminder_requires_positive_minutes():
    _reset()
    assert timer_manager.set_reminder(0, "msg").startswith("Refused")
    assert timer_manager.set_reminder(-2, "msg").startswith("Refused")


def test_cancel_timer_specific():
    _reset()
    timer_manager.set_timer(0.01)
    result = timer_manager.cancel_timer(1)
    assert result == "Cancelled timer 1."
    assert timer_manager.list_timers() == []


def test_cancel_timer_nonexistent():
    _reset()
    assert timer_manager.cancel_timer(99) == "No timer with id 99 is running."


def test_cancel_timer_all():
    _reset()
    timer_manager.set_timer(0.01)
    timer_manager.set_reminder(0.01, "drink water")
    result = timer_manager.cancel_timer(None)
    assert "Cancelled 2 timer(s)" in result
    assert timer_manager.list_timers() == []


def test_list_timers_shows_remaining():
    _reset()
    timer_manager.set_timer(0.01, "short timer")
    lines = timer_manager.list_timers()
    assert any("short timer" in line for line in lines)


def test_timer_fires_speak_and_publish():
    _reset()
    calls = []

    class FakeFeedback:
        def speak(self, text):
            calls.append(("speak", text))

    class FakePublish:
        def __call__(self, event):
            calls.append(("publish", event.text))

    timer_manager.configure(feedback=FakeFeedback(), publish=FakePublish())

    # 0.01 minutes = 0.6 seconds; wait long enough for the daemon thread to fire.
    timer_manager.set_timer(0.01, "wake up")
    time.sleep(1.0)
    assert ("speak", "wake up") in calls
    assert any(c[0] == "publish" and c[1] == "wake up" for c in calls)
