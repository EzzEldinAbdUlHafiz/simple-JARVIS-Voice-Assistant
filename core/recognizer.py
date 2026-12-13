"""Speech recogniser interface and Google implementation.

Wraps SpeechRecognition's recognise_google behind a swappable
Recognizer interface. ``transcribe`` returns a typed :class:`CommandResult`
instead of raw text or exceptions, so every failure mode is handled
explicitly by the listening loop.
"""

import socket
import time
from urllib.error import URLError

import speech_recognition as sr

import config
from core.listener import CommandResult, ResultKind


class Recognizer:
    """Interface for turning audio into a typed CommandResult."""

    def transcribe(self, audio: sr.AudioData) -> CommandResult:
        """Transcribe audio data into a typed result."""
        raise NotImplementedError("Recognizer.transcribe is not implemented yet.")


class GoogleRecognizer(Recognizer):
    """Google free web service implementation of the Recognizer interface.

    Uses ``recognize_google`` with language="en-US". Maps SpeechRecognition
    exceptions to typed result kinds:

    - ``UnknownValueError`` -> UNINTELLIGIBLE
    - ``RequestError``, timeouts, socket/urllib errors -> SERVICE_FAILURE
    - Any other exception -> SERVICE_FAILURE
    """

    def __init__(self) -> None:
        self._recognizer = sr.Recognizer()
        # Cap one recognition request so a black-holed connection cannot
        # hang the listening loop indefinitely (Step 12 hardening).
        self._recognizer.operation_timeout = config.RECOGNITION_TIMEOUT

    @property
    def _sr_recognizer(self) -> sr.Recognizer:
        """Expose the underlying recogniser for configuration by the mic source."""
        return self._recognizer

    def transcribe(self, audio: sr.AudioData) -> CommandResult:
        """Transcribe audio using Google's web service.

        Latency is measured around the ``recognize_google`` call only.
        """
        start = time.monotonic()
        try:
            text = self._recognizer.recognize_google(audio, language="en-US")
        except sr.UnknownValueError:
            latency_ms = int((time.monotonic() - start) * 1000)
            return CommandResult(
                kind=ResultKind.UNINTELLIGIBLE,
                text="",
                error_detail="Speech detected but not understood.",
                latency_ms=latency_ms,
            )
        except sr.RequestError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            return CommandResult(
                kind=ResultKind.SERVICE_FAILURE,
                text="",
                error_detail=f"Recognition service error: {exc}",
                latency_ms=latency_ms,
            )
        except (socket.error, URLError) as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            return CommandResult(
                kind=ResultKind.SERVICE_FAILURE,
                text="",
                error_detail=f"Network error: {exc}",
                latency_ms=latency_ms,
            )
        except Exception as exc:  # pragma: no cover - defensive
            latency_ms = int((time.monotonic() - start) * 1000)
            return CommandResult(
                kind=ResultKind.SERVICE_FAILURE,
                text="",
                error_detail=f"Unexpected recognition error: {exc}",
                latency_ms=latency_ms,
            )

        latency_ms = int((time.monotonic() - start) * 1000)
        return CommandResult(
            kind=ResultKind.SPEECH,
            text=text,
            error_detail="",
            latency_ms=latency_ms,
        )
