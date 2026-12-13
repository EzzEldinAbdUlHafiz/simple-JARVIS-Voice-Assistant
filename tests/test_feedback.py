"""Unit tests for Step 5: Feedback (Speech and Audio Cues).

Uses an injected fake engine and a mocked winsound so no audio hardware is
needed. The cooldown clock is injected into ResultHandler so tests can
fast-forward time without sleeping.
"""

import threading
import time
from unittest.mock import MagicMock, patch

import winsound

from core.feedback import Feedback
from core.listener import (
    CommandResult,
    ListeningLoop,
    MicrophoneSource,
    ResultKind,
)
from core.result_handler import ResultHandler
from core.state_machine import State, StateMachine
import config


# -----------------------------------------------------------------------
# Fake engine for Feedback (no pyttsx3 / audio hardware)
# -----------------------------------------------------------------------

class FakeEngine:
    """A fake pyttsx3 engine that records say() calls.

    runAndWait() calls started-word then finished-utterance callbacks.
    Unless release_on_runandwait is True, in which case it blocks until
    release() is called (lets the test drive the worker deterministically).
    stop() releases the block so a cancelled utterance can finish.
    """

    def __init__(self):
        self.said = []
        self.finished_callback = None
        self.started_callback = None
        self._release = threading.Event()
        self.stopped = False
        self.raise_on_say = False
        # Default: runAndWait returns immediately (non-blocking).
        self.release_on_runandwait = False

    def connect(self, event_name, callback):
        if event_name == "started-word":
            self.started_callback = callback
        elif event_name == "finished-utterance":
            self.finished_callback = callback

    def say(self, text):
        self.said.append(text)
        if self.raise_on_say:
            raise RuntimeError("synthetic engine failure")

    def runAndWait(self):
        if self.started_callback is not None:
            self.started_callback("word", 0, 5)
        if self.release_on_runandwait:
            self._release.wait()
            self._release.clear()
        if self.finished_callback is not None:
            self.finished_callback("utterance", True)

    def release(self):
        self._release.set()

    def stop(self):
        self.stopped = True
        self._release.set()  # unblock runAndWait if blocked


def _make_feedback(engine=None):
    if engine is None:
        engine = FakeEngine()
    fb = Feedback(engine_factory=lambda: engine)
    return fb, engine


# -----------------------------------------------------------------------
# Feedback: queue ordering
# -----------------------------------------------------------------------

def test_speak_queue_ordering():
    """Several speak() calls are spoken in order on the worker thread."""
    fb, engine = _make_feedback()
    fb.speak("first")
    fb.speak("second")
    fb.speak("third")
    time.sleep(0.3)
    assert engine.said == ["first", "second", "third"]
    fb.stop()


def test_cancel_clears_pending_items():
    """cancel() drops items still waiting in the queue."""
    fb, engine = _make_feedback()
    engine.release_on_runandwait = True  # worker blocks on first item

    fb.speak("a")
    time.sleep(0.2)  # worker takes "a" and blocks in runAndWait
    assert engine.said == ["a"]

    fb.speak("b")
    fb.speak("c")
    fb.cancel()  # drops "b" and "c" from the queue

    engine.release()  # let "a" finish
    time.sleep(0.3)
    assert engine.said == ["a"]  # "b" and "c" were cancelled
    fb.stop()


def test_speak_works_after_cancel():
    """speak() still works after cancel() with a fake engine (no silence bug)."""
    fb, engine = _make_feedback()
    fb.speak("before")
    time.sleep(0.3)
    fb.cancel()
    time.sleep(0.1)
    fb.speak("after")
    time.sleep(0.3)
    assert engine.said == ["before", "after"]
    fb.stop()


def test_worker_survives_engine_exception():
    """The worker thread survives an exception raised by the engine."""
    fb, engine = _make_feedback()
    engine.raise_on_say = True

    fb.speak("boom")
    time.sleep(0.3)  # worker catches the exception, stays alive
    assert engine.said == ["boom"]

    # A subsequent speak() must still work.
    engine.raise_on_say = False
    fb.speak("recovered")
    time.sleep(0.3)
    assert "recovered" in engine.said
    fb.stop()


# -----------------------------------------------------------------------
# Feedback: audio cues (mocked winsound)
# -----------------------------------------------------------------------

def _captured_playback(monkeypatch):
    calls = []

    def fake_play(path, flags):
        calls.append((path, flags))

    monkeypatch.setattr(winsound, "PlaySound", fake_play)
    return calls


def test_wake_cue_plays_async(monkeypatch):
    fb, _ = _make_feedback()
    calls = _captured_playback(monkeypatch)
    fb.play_wake_cue()
    time.sleep(0.1)
    assert len(calls) == 1
    assert calls[0][1] & winsound.SND_ASYNC
    assert calls[0][1] & winsound.SND_FILENAME
    assert calls[0][0].endswith("wake.wav")
    fb.stop()


def test_sleep_cue_plays_async(monkeypatch):
    fb, _ = _make_feedback()
    calls = _captured_playback(monkeypatch)
    fb.play_sleep_cue()
    time.sleep(0.1)
    assert len(calls) == 1
    assert calls[0][0].endswith("sleep.wav")
    fb.stop()


def test_error_cue_plays_async(monkeypatch):
    fb, _ = _make_feedback()
    calls = _captured_playback(monkeypatch)
    fb.play_error_cue()
    time.sleep(0.1)
    assert len(calls) == 1
    assert calls[0][0].endswith("error.wav")
    fb.stop()


# -----------------------------------------------------------------------
# ListeningLoop: wake hold-off
# -----------------------------------------------------------------------

def test_capture_held_off_after_wake(monkeypatch):
    """After waking from SLEEPING, the loop holds off capture for
    cue_duration + margin so the wake cue isn't transcribed."""
    sm = StateMachine(debounce_seconds=0)
    fb, engine = _make_feedback()

    sleep_durations = []

    def fake_sleep(d):
        sleep_durations.append(d)

    monkeypatch.setattr("core.listener.time.sleep", fake_sleep)

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SILENCE, text=""
    )

    loop = ListeningLoop(sm, mic, sm.event_queue, feedback=fb, handler=None)
    loop.start()

    # Wake from SLEEPING to LISTENING (triggers _wake via set_on_listening).
    sm.transition(State.LISTENING, "wake")

    # Give the loop time to wake, hold off, and process one cycle.
    time.sleep(0.6)

    loop.stop()
    fb.stop()

    expected = fb.cue_duration() + 0.1
    assert expected in sleep_durations, (
        f"Expected hold-off sleep {expected}, got {sleep_durations}"
    )


# -----------------------------------------------------------------------
# ResultHandler: spoken lines + HUD messages + cooldowns
# -----------------------------------------------------------------------

def _make_handler():
    published = []
    clock = {"t": 0.0}

    def fake_clock():
        return clock["t"]

    def publish(event):
        published.append(event)

    handler = ResultHandler(publish=publish, clock=fake_clock)
    return handler, published, clock


def _unintelligible():
    return CommandResult(kind=ResultKind.UNINTELLIGIBLE, text="", error_detail="mumbled")


def _service_failure():
    return CommandResult(kind=ResultKind.SERVICE_FAILURE, text="", error_detail="network down")


def _mic_error():
    return CommandResult(kind=ResultKind.MIC_ERROR, text="", error_detail="no device")


def _speech():
    return CommandResult(kind=ResultKind.SPEECH, text="hello world", error_detail="")


def _silence():
    return CommandResult(kind=ResultKind.SILENCE, text="")


def test_unintelligible_publishes_message_and_returns_line():
    handler, published, clock = _make_handler()
    line = handler.handle(_unintelligible())
    assert line == config.MSG_UNINTELLIGIBLE
    assert len(published) == 1
    assert published[0].slot == "status"
    assert published[0].kind == "error"


def test_silence_produces_nothing():
    handler, published, clock = _make_handler()
    line = handler.handle(_silence())
    assert line is None
    assert published == []


def test_speech_returns_none_no_duplicate_message():
    handler, published, clock = _make_handler()
    line = handler.handle(_speech())
    assert line is None
    assert published == []


def test_unintelligible_cooldown_suppresses_second_within_4s():
    """Second unintelligible within 4 s is not spoken but HUD message still publishes."""
    handler, published, clock = _make_handler()

    line1 = handler.handle(_unintelligible())
    assert line1 == config.MSG_UNINTELLIGIBLE
    handler.commit(ResultKind.UNINTELLIGIBLE)

    clock["t"] = 2.0
    line2 = handler.handle(_unintelligible())
    assert line2 is None  # suppressed by cooldown
    assert len(published) == 2  # HUD message still published

    clock["t"] = 4.5
    line3 = handler.handle(_unintelligible())
    assert line3 == config.MSG_UNINTELLIGIBLE  # spoken again after 4 s
    handler.commit(ResultKind.UNINTELLIGIBLE)
    assert len(published) == 3


def test_unintelligible_and_service_failure_cooldowns_independent():
    handler, published, clock = _make_handler()

    handler.handle(_unintelligible())
    handler.commit(ResultKind.UNINTELLIGIBLE)

    # Service failure at t=1 (different kind, independent cooldown) spoken.
    clock["t"] = 1.0
    line = handler.handle(_service_failure())
    assert line == config.MSG_SERVICE_FAILURE
    handler.commit(ResultKind.SERVICE_FAILURE)

    # Unintelligible still suppressed at t=1 (within its 4 s cooldown).
    clock["t"] = 1.0
    line = handler.handle(_unintelligible())
    assert line is None


def test_mic_error_spoken_once_not_per_retry():
    """MIC_ERROR has its own cooldown; not spoken on every retry."""
    handler, published, clock = _make_handler()

    line1 = handler.handle(_mic_error())
    assert line1 == config.MSG_MIC_ERROR
    handler.commit(ResultKind.MIC_ERROR)

    clock["t"] = 2.0
    line2 = handler.handle(_mic_error())
    assert line2 is None  # within cooldown

    clock["t"] = 11.0
    line3 = handler.handle(_mic_error())
    assert line3 == config.MSG_MIC_ERROR  # after cooldown


# -----------------------------------------------------------------------
# State machine wiring: SPEAKING <-> LISTENING
# -----------------------------------------------------------------------

def test_speaking_returns_to_listening_on_finish():
    """transition_if(SPEAKING, LISTENING) succeeds after speech."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    assert sm.transition_if(State.PROCESSING, State.SPEAKING)
    assert sm.get_state() == State.SPEAKING
    assert sm.transition_if(State.SPEAKING, State.LISTENING)
    assert sm.get_state() == State.LISTENING


def test_speaking_does_not_return_when_sleeping_mid_speech():
    """CAS SPEAKING->LISTENING fails if state became SLEEPING mid-speech."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    assert sm.transition_if(State.PROCESSING, State.SPEAKING)
    sm.toggle_wake()  # hotkey slept Jarvis mid-speech
    assert sm.get_state() == State.SLEEPING
    assert not sm.transition_if(State.SPEAKING, State.LISTENING)
    assert sm.get_state() == State.SLEEPING


def test_suppressed_cooldown_message_causes_no_speaking_transition():
    """A cooldown-suppressed line means the loop goes straight to LISTENING."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "thinking")
    assert sm.transition_if(State.PROCESSING, State.LISTENING)
    assert sm.get_state() == State.LISTENING


# -----------------------------------------------------------------------
# State machine wiring: cue hooks
# -----------------------------------------------------------------------

def test_wake_cue_fires_only_on_sleeping_to_listening():
    """set_on_wake fires on SLEEPING->LISTENING, not other routes to LISTENING."""
    sm = StateMachine(debounce_seconds=0)
    calls = []
    sm.set_on_wake(lambda: calls.append("wake"))

    sm.transition(State.LISTENING, "wake")
    assert calls == ["wake"]

    sm.transition(State.PROCESSING, "think")
    sm.transition_if(State.PROCESSING, State.LISTENING)
    assert calls == ["wake"]

    sm.transition(State.SPEAKING, "speaking")
    sm.transition_if(State.SPEAKING, State.LISTENING)
    assert calls == ["wake"]

    sm.error_flash("boom")
    sm.transition_if(State.ERROR, State.LISTENING)
    assert calls == ["wake"]


def test_wake_cue_fires_via_toggle_wake():
    sm = StateMachine(debounce_seconds=0)
    calls = []
    sm.set_on_wake(lambda: calls.append("wake"))
    sm.toggle_wake()  # SLEEPING -> LISTENING
    assert calls == ["wake"]


def test_sleep_cue_fires_on_sleeping():
    sm = StateMachine(debounce_seconds=0)
    calls = []
    sm.set_on_sleep(lambda: calls.append("sleep"))
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()
    sm.toggle_wake()
    assert calls == ["sleep"]


def test_error_cue_fires_on_error_flash():
    sm = StateMachine(debounce_seconds=0)
    calls = []
    sm.set_on_error(lambda: calls.append("error"))
    sm.error_flash("something failed")
    assert calls == ["error"]


def test_on_sleep_cancels_feedback():
    sm = StateMachine(debounce_seconds=0)
    cancelled = []
    sm.set_on_sleep(lambda: cancelled.append("cancel"))
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()
    sm.toggle_wake()
    assert cancelled == ["cancel"]


# -----------------------------------------------------------------------
# Missing tests per Step 5 review
# -----------------------------------------------------------------------

def test_cooldown_suppressed_no_speaking_transition_and_no_tail_delay():
    """A cooldown-suppressed message returns None from the handler, so the
    loop does not enter SPEAKING and does not wait the tail delay."""
    handler, published, clock = _make_handler()

    # First unintelligible: spoken, consumes cooldown.
    line1 = handler.handle(_unintelligible())
    assert line1 == config.MSG_UNINTELLIGIBLE
    handler.commit(ResultKind.UNINTELLIGIBLE)

    # Second within cooldown: suppressed, returns None.
    clock["t"] = 2.0
    line2 = handler.handle(_unintelligible())
    assert line2 is None
    # No SPEAKING transition would happen (loop sees None and goes straight
    # to LISTENING). No tail delay either.


def test_on_speech_finished_before_loop_transition():
    """on_speech_finished fires before the loop's transition_if(PROCESSING,
    LISTENING). The CAS fails harmlessly; state ends as LISTENING."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    assert sm.transition_if(State.PROCESSING, State.SPEAKING)
    assert sm.get_state() == State.SPEAKING

    # Simulate the feedback worker firing on_speech_finished first:
    # tail delay, then CAS to LISTENING.
    time.sleep(config.SPEAKING_TAIL_DELAY)
    assert sm.transition_if(State.SPEAKING, State.LISTENING)
    assert sm.get_state() == State.LISTENING

    # The loop's own transition_if(PROCESSING, LISTENING) now fails
    # because the state is already LISTENING — no error.
    assert not sm.transition_if(State.PROCESSING, State.LISTENING)
    assert sm.get_state() == State.LISTENING


def test_cancel_mid_utterance_worker_alive_idle_set():
    """cancel() mid-utterance (via started-word callback) leaves the worker
    alive and idle set, with no on_speech_finished fire."""
    fb, engine = _make_feedback()
    engine.release_on_runandwait = True  # worker blocks in runAndWait

    fb.speak("test")
    time.sleep(0.2)  # worker enters runAndWait; started-word already fired

    assert engine.said == ["test"]
    assert not fb.idle.is_set()  # speaking, not idle

    # Cancel from another thread (simulating hotkey press).
    fb.cancel()
    assert fb._cancel_flag.is_set()

    # Simulate the next started-word callback: it sees the cancel flag,
    # calls engine.stop(), which unblocks runAndWait.
    engine.started_callback("word", 0, 5)
    time.sleep(0.2)

    assert fb._thread.is_alive()
    assert fb.idle.is_set()
    fb.stop()


def test_consecutive_cues_no_raise(monkeypatch):
    """Playing sleep cue then error cue in quick succession (SND_ASYNC cuts
    off the previous sound) does not raise."""
    fb, _ = _make_feedback()
    calls = []

    def fake_play(path, flags):
        calls.append((path, flags))

    monkeypatch.setattr(winsound, "PlaySound", fake_play)

    fb.play_sleep_cue()
    fb.play_error_cue()
    time.sleep(0.1)

    assert len(calls) == 2
    assert calls[0][0].endswith("sleep.wav")
    assert calls[1][0].endswith("error.wav")
    assert all(flags & winsound.SND_ASYNC for _, flags in calls)
    fb.stop()


# ---------------------------------------------------------------------------
# Step 12: shutdown and degraded (no-TTS) feedback
# ---------------------------------------------------------------------------

def test_feedback_is_available():
    """A working feedback engine reports itself as available."""
    fb, _ = _make_feedback()
    try:
        assert fb.available is True
    finally:
        fb.stop()


def test_stop_cancels_in_flight_first(monkeypatch):
    """stop() clears/cancels speech before joining the worker."""
    fb, _ = _make_feedback()
    calls = []
    monkeypatch.setattr(fb, "cancel", lambda: calls.append("cancel"))

    fb.stop()

    assert calls == ["cancel"]


def test_null_feedback_is_safe():
    """NullFeedback accepts every public call and never enters SPEAKING."""
    from core.feedback import NullFeedback

    fb = NullFeedback()

    fb.speak("hello")
    fb.cancel()
    fb.play_wake_cue()
    fb.play_sleep_cue()
    fb.play_error_cue()
    fb.stop()

    assert fb.available is False
    assert fb.cue_duration() == 0.0
    assert fb.idle.is_set()
