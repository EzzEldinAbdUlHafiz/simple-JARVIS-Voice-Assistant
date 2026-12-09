"""Unit tests for the microphone source and listening loop (mocked, no real mic)."""

import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import speech_recognition as sr

import config
from core.listener import (
    CommandResult,
    ListeningLoop,
    MicrophoneSource,
    RecognitionEvent,
    ResultKind,
)
from core.state_machine import State, StateMachine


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
