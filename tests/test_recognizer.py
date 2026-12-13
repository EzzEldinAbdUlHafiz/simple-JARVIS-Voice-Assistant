"""Unit tests for the Google recogniser (mocked, no real mic or network)."""

import time
from unittest.mock import MagicMock, patch

import speech_recognition as sr

from core.listener import CommandResult, ResultKind
from core.recognizer import GoogleRecognizer


def test_transcribe_returns_speech_on_success() -> None:
    """Successful recognition returns SPEECH with the text and latency."""
    reg = GoogleRecognizer()
    with patch.object(reg._recognizer, "recognize_google", return_value="hello jarvis"):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SPEECH
    assert result.text == "hello jarvis"
    assert result.error_detail == ""
    assert result.latency_ms >= 0


def test_transcribe_unknown_value_error() -> None:
    """UnknownValueError maps to UNINTELLIGIBLE."""
    reg = GoogleRecognizer()
    with patch.object(
        reg._recognizer, "recognize_google", side_effect=sr.UnknownValueError()
    ):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.UNINTELLIGIBLE
    assert result.text == ""
    assert "not understood" in result.error_detail


def test_transcribe_request_error() -> None:
    """RequestError maps to SERVICE_FAILURE."""
    reg = GoogleRecognizer()
    with patch.object(
        reg._recognizer, "recognize_google", side_effect=sr.RequestError("down")
    ):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SERVICE_FAILURE
    assert result.text == ""
    assert "service" in result.error_detail.lower()


def test_transcribe_socket_error() -> None:
    """socket.error maps to SERVICE_FAILURE."""
    import socket

    reg = GoogleRecognizer()
    with patch.object(
        reg._recognizer, "recognize_google", side_effect=socket.error("no route")
    ):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SERVICE_FAILURE
    assert "network" in result.error_detail.lower()


def test_transcribe_urlerror() -> None:
    """urllib.error.URLError maps to SERVICE_FAILURE."""
    from urllib.error import URLError

    reg = GoogleRecognizer()
    with patch.object(
        reg._recognizer, "recognize_google", side_effect=URLError("no net")
    ):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SERVICE_FAILURE


def test_transcribe_generic_exception() -> None:
    """Any other exception maps to SERVICE_FAILURE."""
    reg = GoogleRecognizer()
    with patch.object(
        reg._recognizer, "recognize_google", side_effect=RuntimeError("boom")
    ):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SERVICE_FAILURE
    assert "unexpected" in result.error_detail.lower()


def test_transcribe_measures_latency() -> None:
    """Latency is measured around the transcribe call only."""
    reg = GoogleRecognizer()

    def slow_transcribe(audio, language="en-US"):
        time.sleep(0.05)
        return "hi"

    with patch.object(reg._recognizer, "recognize_google", side_effect=slow_transcribe):
        result = reg.transcribe(MagicMock(sr.AudioData))

    assert result.kind == ResultKind.SPEECH
    assert result.latency_ms >= 40  # ~50 ms sleep


def test_sr_recognizer_property_exposes_underlying() -> None:
    """_sr_recognizer property returns the underlying speech_recognition.Recognizer."""
    reg = GoogleRecognizer()
    assert isinstance(reg._sr_recognizer, sr.Recognizer)


def test_operation_timeout_is_configured() -> None:
    """A recognition request cannot hang forever on a dead network."""
    import config

    reg = GoogleRecognizer()
    assert reg._recognizer.operation_timeout == config.RECOGNITION_TIMEOUT
