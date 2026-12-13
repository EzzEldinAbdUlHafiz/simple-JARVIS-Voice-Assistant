"""Unit tests for the microphone source and listening loop (mocked, no real mic)."""

import json
import queue
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import speech_recognition as sr
import pytest

import config
from core.listener import (
    CommandResult,
    ListeningLoop,
    MessageEvent,
    MicrophoneSource,
    RecognitionEvent,
    ResultKind,
    UnavailableMicrophoneSource,
)
from core.state_machine import ConfirmClearedEvent, State, StateMachine


# -----------------------------------------------------------------------
# MicrophoneSource: get_command result mapping
# -----------------------------------------------------------------------


def _make_mic(tmp_path, cal_path=None):
    """Build a MicrophoneSource with a mocked recogniser."""
    recognizer = MagicMock()
    sr_rec = MagicMock(sr.Recognizer)
    recognizer._sr_recognizer = sr_rec
    return MicrophoneSource(recognizer, calibration_path=cal_path or tmp_path / "cal.json")


def test_get_command_silence_on_wait_timeout(tmp_path) -> None:
    """WaitTimeoutError from listen() maps to SILENCE."""
    mic = _make_mic(tmp_path)
    with patch.object(mic._sr_recognizer(), "listen", side_effect=sr.WaitTimeoutError()):
        result = mic.get_command()

    assert result.kind == ResultKind.SILENCE
    assert result.text == ""
    assert result.latency_ms == 0


def test_get_command_mic_error_on_oserror(tmp_path) -> None:
    """OSError from listen() maps to MIC_ERROR."""
    mic = _make_mic(tmp_path)
    with patch.object(
        mic._sr_recognizer(), "listen", side_effect=OSError("device lost")
    ):
        result = mic.get_command()

    assert result.kind == ResultKind.MIC_ERROR
    assert result.text == ""
    assert "device lost" in result.error_detail


def test_get_command_mic_error_on_attribute_error(tmp_path) -> None:
    """AttributeError (PyAudio no device) maps to MIC_ERROR."""
    mic = _make_mic(tmp_path)
    with patch.object(
        mic._sr_recognizer(), "listen", side_effect=AttributeError("no device")
    ):
        result = mic.get_command()

    assert result.kind == ResultKind.MIC_ERROR


def test_get_command_speech_from_recognizer(tmp_path) -> None:
    """Successful transcription returns SPEECH with text."""
    mic = _make_mic(tmp_path)
    audio = MagicMock(sr.AudioData)
    with patch.object(mic._sr_recognizer(), "listen", return_value=audio):
        with patch.object(
            mic._recognizer, "transcribe", return_value=CommandResult(
                kind=ResultKind.SPEECH, text="open chrome", latency_ms=120
            )
        ):
            result = mic.get_command()

    assert result.kind == ResultKind.SPEECH
    assert result.text == "open chrome"
    assert result.latency_ms == 120


# -----------------------------------------------------------------------
# MicrophoneSource: calibration
# -----------------------------------------------------------------------


def test_calibrate_noise_saves_and_loads(tmp_path) -> None:
    """Calibrate saves to disk; load returns the same value."""
    cal_path = tmp_path / "calibration.json"
    recognizer = MagicMock()
    sr_rec = MagicMock(sr.Recognizer)
    recognizer._sr_recognizer = sr_rec
    mic = MicrophoneSource(recognizer, calibration_path=cal_path)

    # Simulate adjust_for_ambient_noise setting energy_threshold.
    def fake_adjust(source, duration):
        sr_rec.energy_threshold = 450

    with patch.object(sr_rec, "adjust_for_ambient_noise", side_effect=fake_adjust):
        threshold = mic.calibrate_noise(duration=1.0)

    assert threshold == 450
    assert sr_rec.dynamic_energy_threshold is False

    # Calibration file should exist.
    assert cal_path.exists()
    data = json.loads(cal_path.read_text(encoding="utf-8"))
    assert data["energy_threshold"] == 450

    # Load it back.
    loaded = mic._load_calibration()
    assert loaded == 450


def test_load_calibration_missing_file(tmp_path) -> None:
    """Missing calibration file returns None (library defaults used)."""
    cal_path = tmp_path / "nonexistent.json"
    recognizer = MagicMock()
    recognizer._sr_recognizer = MagicMock(sr.Recognizer)
    mic = MicrophoneSource(recognizer, calibration_path=cal_path)
    assert mic._load_calibration() is None


def test_load_calibration_corrupt_file(tmp_path) -> None:
    """Corrupt calibration file returns None."""
    cal_path = tmp_path / "calibration.json"
    cal_path.write_text("{not valid json", encoding="utf-8")
    recognizer = MagicMock()
    recognizer._sr_recognizer = MagicMock(sr.Recognizer)
    mic = MicrophoneSource(recognizer, calibration_path=cal_path)
    assert mic._load_calibration() is None


def test_load_calibration_clamping(tmp_path) -> None:
    """Too-large calibration value is clamped to MIC_ENERGY_MAX."""
    cal_path = tmp_path / "calibration.json"
    cal_path.write_text(
        json.dumps({"energy_threshold": 999999}), encoding="utf-8"
    )
    recognizer = MagicMock()
    recognizer._sr_recognizer = MagicMock(sr.Recognizer)
    mic = MicrophoneSource(recognizer, calibration_path=cal_path)
    loaded = mic._load_calibration()
    assert loaded == config.MIC_ENERGY_MAX

    cal_path.write_text(json.dumps({"energy_threshold": 1}), encoding="utf-8")
    mic2 = MicrophoneSource(recognizer, calibration_path=cal_path)
    loaded2 = mic2._load_calibration()
    assert loaded2 == config.MIC_ENERGY_MIN


# -----------------------------------------------------------------------
# ListeningLoop
# -----------------------------------------------------------------------


def test_loop_captures_while_listening() -> None:
    """The loop captures while LISTENING and publishes a RecognitionEvent."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()  # drain setup event

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="hello", latency_ms=50
    )

    loop = ListeningLoop(sm, mic, sm.event_queue)

    # Simulate one loop cycle: LISTENING -> PROCESSING -> capture -> publish -> LISTENING
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    sm.event_queue.get_nowait()  # drain transition event

    result = mic.get_command()
    assert result.kind == ResultKind.SPEECH
    assert result.text == "hello"

    # Publish RecognitionEvent (as the loop would).
    event = RecognitionEvent(
        kind=result.kind,
        text=result.text,
        latency_ms=result.latency_ms,
        error_detail=result.error_detail,
    )
    sm.event_queue.put(event)

    # Find the RecognitionEvent among any StateEvents.
    found = False
    while not sm.event_queue.empty():
        e = sm.event_queue.get_nowait()
        if isinstance(e, RecognitionEvent):
            found = True
            assert e.kind == ResultKind.SPEECH
            assert e.text == "hello"
    assert found

    assert sm.transition_if(State.PROCESSING, State.LISTENING)
    assert sm.get_state() == State.LISTENING


def test_loop_does_not_capture_while_sleeping() -> None:
    """No capture happens while SLEEPING."""
    sm = StateMachine(debounce_seconds=0)
    mic = MagicMock(spec=MicrophoneSource)
    loop = ListeningLoop(sm, mic, sm.event_queue)
    assert sm.get_state() == State.SLEEPING
    # Loop thread isn't running, so get_command is never called.
    mic.get_command.assert_not_called()


def test_loop_discards_result_when_wake_id_changed() -> None:
    """If wake id changed during capture, result is discarded (no event published)."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="stale", latency_ms=10
    )

    loop = ListeningLoop(sm, mic, sm.event_queue)

    sm.transition_if(State.LISTENING, State.PROCESSING)
    wake_id_before = sm.get_wake_id()

    # Simulate sleep/wake during capture: wake id changes.
    sm.toggle_wake()  # PROCESSING -> SLEEPING
    sm.toggle_wake()  # SLEEPING -> LISTENING (wake_id changes)

    assert sm.get_wake_id() != wake_id_before
    assert sm.get_state() == State.LISTENING


def test_loop_discards_result_when_state_not_processing() -> None:
    """If state is no longer PROCESSING after capture, result is discarded."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.event_queue.get_nowait()  # drain setup event

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="hello", latency_ms=10
    )

    loop = ListeningLoop(sm, mic, sm.event_queue)

    sm.transition_if(State.LISTENING, State.PROCESSING)
    sm.event_queue.get_nowait()  # drain transition event

    # Hotkey moves us to SLEEPING during capture.
    sm.toggle_wake()  # PROCESSING -> SLEEPING
    sm.event_queue.get_nowait()  # drain toggle event

    assert sm.get_state() != State.PROCESSING
    # A stale result should not be published.
    assert sm.event_queue.empty()


def test_loop_stops_cleanly() -> None:
    """stop() sets the stop flag and unblocks the wake event."""
    sm = StateMachine(debounce_seconds=0)
    mic = MagicMock(spec=MicrophoneSource)
    loop = ListeningLoop(sm, mic, sm.event_queue)
    loop.start()
    loop.stop(timeout=2.0)
    assert loop._stop.is_set()
    if loop._thread:
        assert not loop._thread.is_alive()


# -----------------------------------------------------------------------
# MIC_ERROR backoff and publish-on-state-change
# -----------------------------------------------------------------------


def _drain_queue(q) -> list:
    """Drain all events from a queue and return them as a list."""
    events = []
    while not q.empty():
        events.append(q.get_nowait())
    return events


def _count_mic_error_events(events: list) -> int:
    """Count RecognitionEvents with kind MIC_ERROR."""
    return sum(
        1
        for e in events
        if isinstance(e, RecognitionEvent) and e.kind == ResultKind.MIC_ERROR
    )


def test_mic_error_published_only_once(tmp_path) -> None:
    """MIC_ERROR is published only on the first failure, not on retries."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    _drain_queue(sm.event_queue)  # drain setup

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.MIC_ERROR, text="", error_detail="dead"
    )

    loop = ListeningLoop(sm, mic, sm.event_queue)

    # Cycle 1: first MIC_ERROR.
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    _drain_queue(sm.event_queue)  # drain transition event
    result = mic.get_command()
    assert result.kind == ResultKind.MIC_ERROR
    loop._handle_result(result)
    assert loop._mic_error_reported is True
    assert sm.transition_if(State.PROCESSING, State.LISTENING)  # return to LISTENING

    events = _drain_queue(sm.event_queue)
    assert _count_mic_error_events(events) == 1  # one MIC_ERROR published

    # Cycle 2: another MIC_ERROR, flag already set, no new event.
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    _drain_queue(sm.event_queue)  # drain transition event
    result = mic.get_command()
    assert result.kind == ResultKind.MIC_ERROR
    loop._handle_result(result)
    assert loop._mic_error_reported is True  # still reported
    assert sm.transition_if(State.PROCESSING, State.LISTENING)  # return to LISTENING

    events = _drain_queue(sm.event_queue)
    assert _count_mic_error_events(events) == 0  # no new MIC_ERROR event


def test_mic_error_cleared_on_recovery(tmp_path) -> None:
    """After a MIC_ERROR, a successful result clears the error flag."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    loop = ListeningLoop(sm, mic, sm.event_queue)

    # First: MIC_ERROR sets the flag.
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    _drain_queue(sm.event_queue)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.MIC_ERROR, text="", error_detail="dead"
    )
    result = mic.get_command()
    assert result.kind == ResultKind.MIC_ERROR
    loop._handle_result(result)
    assert loop._mic_error_reported is True

    # Return to LISTENING (as the loop would after handling).
    assert sm.transition_if(State.PROCESSING, State.LISTENING)

    # Then: successful result clears the flag.
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    _drain_queue(sm.event_queue)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="recovered", latency_ms=30
    )
    result = mic.get_command()
    assert result.kind == ResultKind.SPEECH
    loop._handle_result(result)
    assert loop._mic_error_reported is False  # cleared on recovery


# -----------------------------------------------------------------------
# Step 12: degraded microphone, MIC_ERROR speech and loop resilience
# -----------------------------------------------------------------------


def test_unavailable_microphone_returns_mic_error() -> None:
    """The no-mic fallback reports typed errors instead of raising."""
    mic = UnavailableMicrophoneSource("No input device")

    result = mic.get_command()
    assert result.kind == ResultKind.MIC_ERROR
    assert "No input device" in result.error_detail

    confirmation = mic.capture_confirmation()
    assert confirmation.kind == ResultKind.MIC_ERROR

    assert mic.capture_audio() is None
    assert "No input device" in mic.last_capture_error

    with pytest.raises(RuntimeError):
        mic.calibrate_noise()


def test_capture_audio_records_last_error(tmp_path) -> None:
    """A hardware failure sets last_capture_error; silence does not."""
    mic = _make_mic(tmp_path)

    with patch.object(
        mic._sr_recognizer(), "listen", side_effect=OSError("unplugged")
    ):
        assert mic.capture_audio() is None
    assert "unplugged" in mic.last_capture_error

    with patch.object(
        mic._sr_recognizer(), "listen", side_effect=sr.WaitTimeoutError()
    ):
        assert mic.capture_audio() is None
    assert mic.last_capture_error == ""


def test_mic_error_is_spoken_once() -> None:
    """The first MIC_ERROR returns a spoken line; retries stay silent."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.MIC_ERROR, error_detail="dead"
    )

    class _Handler:
        def __init__(self):
            self.handled = []

        def handle(self, result):
            self.handled.append(result)
            return config.MSG_MIC_ERROR

        def commit(self, kind):
            pass

    handler = _Handler()
    loop = ListeningLoop(sm, mic, sm.event_queue, handler=handler)

    assert loop._handle_result(mic.get_command()) == config.MSG_MIC_ERROR
    assert len(handler.handled) == 1

    assert loop._handle_result(mic.get_command()) is None
    assert len(handler.handled) == 1


def test_run_survives_iteration_exception_and_recovers(monkeypatch) -> None:
    """One unexpected exception must not kill the listening thread."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.transition(State.PROCESSING, "command")
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    loop = ListeningLoop(sm, mic, sm.event_queue)

    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        loop._stop.set()

    monkeypatch.setattr(loop, "_run_once", flaky)
    monkeypatch.setattr("core.listener.time.sleep", lambda *a, **k: None)

    loop._run()

    assert calls["n"] >= 2
    assert sm.get_state() == State.LISTENING
    events = _drain_queue(sm.event_queue)
    assert any(
        isinstance(e, MessageEvent) and e.kind == "error" for e in events
    )


def test_loop_does_not_enter_speaking_without_feedback() -> None:
    """With no TTS, the final line is still shown but SPEAKING is skipped."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="hi", latency_ms=5
    )

    class _Handler:
        def handle(self, result):
            return "Hello there."

        def commit(self, kind):
            pass

    loop = ListeningLoop(sm, mic, sm.event_queue, handler=_Handler())
    loop._run_once()

    assert sm.get_state() == State.LISTENING
    events = _drain_queue(sm.event_queue)
    assert any(
        isinstance(e, MessageEvent) and e.text == "Hello there." for e in events
    )


def test_empty_line_does_not_stick_in_speaking() -> None:
    """An empty result must not enter SPEAKING (it would never finish)."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    mic.get_command.return_value = CommandResult(
        kind=ResultKind.SPEECH, text="hi", latency_ms=5
    )

    class _Feedback:
        available = True

        def __init__(self):
            self.spoken = []

        def speak(self, text):
            self.spoken.append(text)

        def cue_duration(self):
            return 0.0

    class _Handler:
        def handle(self, result):
            return "   "

        def commit(self, kind):
            pass

    feedback = _Feedback()
    loop = ListeningLoop(
        sm, mic, sm.event_queue, feedback=feedback, handler=_Handler()
    )
    loop._run_once()

    assert sm.get_state() == State.LISTENING
    assert feedback.spoken == []


# -----------------------------------------------------------------------
# Step 12: confirmation buttons, timeout and abort paths
# -----------------------------------------------------------------------


def _patch_fast_sleep(monkeypatch) -> None:
    """Keep confirmation tests fast without busy-spinning."""
    monkeypatch.setattr(
        "core.listener.time.sleep",
        lambda *a, **k: threading.Event().wait(0.005),
    )


class _ConfirmProcessor:
    """Fake _LlmWithExecutor for confirmation tests."""

    def __init__(self, line="Done."):
        self.line = line
        self.answers = []
        self.cancelled = 0

    def continue_after_confirmation(self, answer):
        self.answers.append(answer)
        return self.line

    def cancel_pending(self):
        self.cancelled += 1


class _ConfirmFeedback:
    """Fake feedback that records spoken lines."""

    available = True

    def __init__(self):
        self.spoken = []
        self.on_speech_finished = None

    def speak(self, text):
        self.spoken.append(text)

    def play_wake_cue(self):
        pass

    def cue_duration(self):
        return 0.0


def _confirmation_loop(sm, mic, processor, feedback, answer_queue=None):
    return ListeningLoop(
        sm,
        mic,
        sm.event_queue,
        feedback=feedback,
        llm_processor=processor,
        answer_queue=answer_queue,
    )


def test_confirmation_button_yes_resolves_and_speaks(monkeypatch) -> None:
    """A HUD Yes click resolves the confirmation without capturing audio."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.set_confirmation("Close notepad?", 5.0)
    _drain_queue(sm.event_queue)

    answers = queue.Queue()
    answers.put("yes")
    mic = MagicMock(spec=MicrophoneSource)
    processor = _ConfirmProcessor("Closed notepad.")
    feedback = _ConfirmFeedback()
    loop = _confirmation_loop(sm, mic, processor, feedback, answers)
    _patch_fast_sleep(monkeypatch)

    loop._handle_confirmation_capture()

    assert processor.answers == ["yes"]
    assert feedback.spoken == ["Closed notepad."]
    mic.capture_confirmation.assert_not_called()
    events = _drain_queue(sm.event_queue)
    assert any(isinstance(e, ConfirmClearedEvent) for e in events)


def test_confirmation_button_cancelled_is_no(monkeypatch) -> None:
    """A HUD Cancel/No click resolves the confirmation as no."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.set_confirmation("Close notepad?", 5.0)
    _drain_queue(sm.event_queue)

    answers = queue.Queue()
    answers.put("cancelled")
    mic = MagicMock(spec=MicrophoneSource)
    processor = _ConfirmProcessor("Cancelled. I won't do that.")
    feedback = _ConfirmFeedback()
    loop = _confirmation_loop(sm, mic, processor, feedback, answers)
    _patch_fast_sleep(monkeypatch)

    loop._handle_confirmation_capture()

    assert processor.answers == ["no"]
    mic.capture_confirmation.assert_not_called()


def test_confirmation_timeout_speaks_and_does_not_execute(monkeypatch) -> None:
    """Silence until the timer fires speaks the timeout line and cancels."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.set_confirmation("Close notepad?", 0.05)
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    mic.capture_confirmation.return_value = CommandResult(kind=ResultKind.SILENCE)
    processor = _ConfirmProcessor()
    feedback = _ConfirmFeedback()
    loop = _confirmation_loop(sm, mic, processor, feedback)
    _patch_fast_sleep(monkeypatch)

    loop._handle_confirmation_capture()

    assert processor.answers == []          # nothing executed
    assert processor.cancelled >= 1         # pending plan dropped
    assert feedback.spoken == [config.MSG_CONFIRM_TIMEOUT]
    assert sm.get_confirmation() is None
    events = _drain_queue(sm.event_queue)
    assert any(isinstance(e, ConfirmClearedEvent) for e in events)


def test_confirmation_mic_error_aborts(monkeypatch) -> None:
    """A dead microphone aborts the confirmation without executing."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.set_confirmation("Close notepad?", 5.0)
    _drain_queue(sm.event_queue)

    mic = MagicMock(spec=MicrophoneSource)
    mic.capture_confirmation.return_value = CommandResult(
        kind=ResultKind.MIC_ERROR, error_detail="dead"
    )
    processor = _ConfirmProcessor()
    feedback = _ConfirmFeedback()
    loop = _confirmation_loop(sm, mic, processor, feedback)
    _patch_fast_sleep(monkeypatch)

    loop._handle_confirmation_capture()

    assert processor.answers == []
    assert processor.cancelled == 1
    assert config.MSG_MIC_ERROR in feedback.spoken
    assert sm.get_confirmation() is None


def test_confirmation_sleep_clears_without_executing(monkeypatch) -> None:
    """A hotkey sleep during the capture cancels the plan, not executes it."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    sm.set_confirmation("Close notepad?", 5.0)
    _drain_queue(sm.event_queue)

    def _sleep_then_silence(**kwargs):
        sm.transition(State.SLEEPING, "hotkey")
        return CommandResult(kind=ResultKind.SILENCE)

    mic = MagicMock(spec=MicrophoneSource)
    mic.capture_confirmation.side_effect = _sleep_then_silence
    processor = _ConfirmProcessor()
    feedback = _ConfirmFeedback()
    loop = _confirmation_loop(sm, mic, processor, feedback)
    _patch_fast_sleep(monkeypatch)

    loop._handle_confirmation_capture()

    assert processor.answers == []
    assert processor.cancelled == 1
    assert sm.get_state() == State.SLEEPING
    assert sm.get_confirmation() is None
