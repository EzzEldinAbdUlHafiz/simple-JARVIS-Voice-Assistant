"""Voice note tool: record a spoken note and save it as an MP3 audio file.

The microphone capture ends on a pause (or at the configured timeout), so
no transcription or "stop" keyword is needed. Raw PCM audio from
:class:`core.listener.MicrophoneSource` is encoded with the LAME encoder
bundled in the ``lameenc`` wheel — no external ffmpeg install required.

Never raises; returns a spoken confirmation string.
"""

from __future__ import annotations

import datetime
import logging
import sys
from pathlib import Path

import lameenc

import config
from core.listener import MicrophoneSource
from core.recognizer import GoogleRecognizer

log = logging.getLogger(__name__)

# Optional state machine (wired by main) so a note is discarded if the user
# stops Jarvis while it is recording.
_state_machine = None


def configure(state_machine=None) -> None:
    """Wire the state machine so recording can be cancelled by the hotkey."""
    global _state_machine
    _state_machine = state_machine


def _notes_dir() -> Path:
    """Folder for saved notes: "voice notes" next to the code — or next to
    the executable when running frozen (PyInstaller), where ``__file__``
    points inside the temporary extraction folder and may be read-only.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "voice notes"
    return Path(__file__).resolve().parent.parent.parent / "voice notes"


NOTES_DIR = _notes_dir()

# MP3 encoding settings (128 kbps, good quality, mono mic input).
MP3_BITRATE = 128
MP3_QUALITY = 2


def voice_note(arguments: dict) -> str:
    """Record a voice note from the mic and save it as a timestamped MP3.

    The optional ``content`` argument is ignored — notes are audio, not
    text. Recording stops on a pause, after ``config.LISTEN_TIMEOUT``
    when no speech starts, or at ``config.PHRASE_TIME_LIMIT``.

    Returns a spoken-ready confirmation. Never raises.
    """
    state_before = None
    wake_id_before = None
    if _state_machine is not None:
        try:
            state_before = _state_machine.get_state()
            wake_id_before = _state_machine.get_wake_id()
        except Exception:  # pragma: no cover - defensive
            state_before = None

    try:
        mic = MicrophoneSource(GoogleRecognizer())
        audio = mic.capture_audio(
            listen_timeout=config.LISTEN_TIMEOUT,
            phrase_time_limit=config.PHRASE_TIME_LIMIT,
        )
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to set up voice note recording")
        return f"Error: I couldn't record your note ({exc})."

    # If the hotkey stopped Jarvis during the blocking capture, do not save.
    if _state_machine is not None and state_before is not None:
        try:
            if (
                _state_machine.get_wake_id() != wake_id_before
                or _state_machine.get_state() != state_before
            ):
                return "Cancelled."
        except Exception:  # pragma: no cover - defensive
            pass

    if audio is None:
        if getattr(mic, "last_capture_error", ""):
            return config.MSG_MIC_ERROR
        return "I didn't hear anything. Your note was not saved."
    if not audio.frame_data:
        return "Your note was empty. Nothing was saved."
    return _save_note(audio)


def _encode_mp3(audio) -> bytes:
    """Encode raw 16-bit PCM audio from SpeechRecognition to MP3 bytes.

    Raises on an unsupported sample width or when the encoder produces
    no data; callers convert failures to spoken error messages.
    """
    if audio.sample_width != 2:
        raise ValueError(f"unsupported sample width: {audio.sample_width}")
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(MP3_BITRATE)
    encoder.set_in_sample_rate(audio.sample_rate)
    encoder.set_channels(1)
    encoder.set_quality(MP3_QUALITY)
    mp3_data = encoder.encode(audio.frame_data) + encoder.flush()
    if not mp3_data:
        raise ValueError("MP3 encoder produced no output")
    return mp3_data


def _save_note(audio) -> str:
    """Encode the audio and write a timestamped MP3 file. Never raises."""
    try:
        mp3_bytes = _encode_mp3(audio)
        NOTES_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = NOTES_DIR / f"voice_note_{timestamp}.mp3"
        suffix = 1
        while path.exists():  # avoid overwriting two notes in the same second
            path = NOTES_DIR / f"voice_note_{timestamp}_{suffix}.mp3"
            suffix += 1
        path.write_bytes(mp3_bytes)
        log.info("Saved voice note: %s", path)
        return "Saved your voice note."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to save voice note")
        return f"Error: I couldn't save your note ({exc})."
