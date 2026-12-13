"""Tests for the crash reporter (no Tk, no real TTS or audio)."""

import sys
import threading

import config
from core import crash
from core.listener import MessageEvent


class _Collector:
    """Publisher that records events."""

    def __init__(self):
        self.events = []

    def __call__(self, event):
        self.events.append(event)


class _FakeFeedback:
    """Speech sink that records spoken lines."""

    available = True

    def __init__(self):
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)


def test_report_publishes_and_never_raises() -> None:
    """A report publishes one error event and speaks the short line."""
    publish = _Collector()
    feedback = _FakeFeedback()
    reporter = crash.CrashReporter(publish=publish, feedback=feedback)

    reporter.report(ValueError("boom"), "test")

    assert len(publish.events) == 1
    event = publish.events[0]
    assert isinstance(event, MessageEvent)
    assert event.slot == "status"
    assert event.kind == "error"
    assert event.text == config.MSG_INTERNAL_ERROR
    assert feedback.spoken == [config.MSG_INTERNAL_ERROR]


def test_report_survives_failing_publisher_and_feedback() -> None:
    """A broken HUD, feedback engine or state machine cannot make it raise."""

    def bad_publish(event):
        raise RuntimeError("publisher down")

    class _BadFeedback:
        available = True

        def speak(self, text):
            raise RuntimeError("tts down")

    class _BadStateMachine:
        def error_flash(self, message="Error"):
            raise RuntimeError("state machine down")

    reporter = crash.CrashReporter(
        publish=bad_publish,
        feedback=_BadFeedback(),
        state_machine=_BadStateMachine(),
    )

    # Must not raise.
    reporter.report(RuntimeError("original"), "test")


def test_report_throttles_speech() -> None:
    """Two quick failures produce one spoken line but still update the HUD."""
    publish = _Collector()
    feedback = _FakeFeedback()
    reporter = crash.CrashReporter(
        publish=publish, feedback=feedback, speak_cooldown=60.0
    )

    reporter.report(RuntimeError("first"), "one")
    reporter.report(RuntimeError("second"), "two")

    assert feedback.spoken == [config.MSG_INTERNAL_ERROR]
    assert len(publish.events) == 2


def test_install_wraps_all_hooks_and_restores_safely() -> None:
    """install() wires sys/threading/Tk callbacks without raising."""
    publish = _Collector()
    reporter = crash.CrashReporter(publish=publish)
    old_sys = sys.excepthook
    old_thread = threading.excepthook

    class _Root:
        pass

    root = _Root()
    try:
        reporter.install(root)

        assert sys.excepthook is not old_sys
        assert threading.excepthook is not old_thread
        assert callable(root.report_callback_exception)

        root.report_callback_exception(ValueError, ValueError("tk boom"), None)
        assert len(publish.events) == 1
        assert publish.events[0].text == config.MSG_INTERNAL_ERROR
    finally:
        sys.excepthook = old_sys
        threading.excepthook = old_thread
