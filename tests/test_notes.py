"""Tests for core/tools/notes.py — MP3 voice note recording and saving."""

from pathlib import Path

import pytest

import config
import core.tools.notes as notes


class _FakeAudio:
    """Minimal stand-in for speech_recognition.AudioData (raw PCM)."""

    def __init__(self, pcm=None, sample_rate=16000, sample_width=2):
        self.frame_data = pcm if pcm is not None else (b"\x00\x00" * 1600)
        self.sample_rate = sample_rate
        self.sample_width = sample_width


class _FakeMic:
    """Fake MicrophoneSource returning a fixed capture (or None for silence)."""

    def __init__(self, audio):
        self.audio = audio
        self.calls = []

    def capture_audio(self, listen_timeout=None, phrase_time_limit=None):
        self.calls.append((listen_timeout, phrase_time_limit))
        return self.audio


def _patch_mic(monkeypatch, audio):
    fake = _FakeMic(audio)
    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: fake)
    return fake


def _is_mp3(data: bytes) -> bool:
    """MP3 frame sync: first byte 0xFF, next three high bits set."""
    return len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0


def test_voice_note_saves_mp3(monkeypatch, tmp_path) -> None:
    """A captured phrase is saved as a real MP3 file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, _FakeAudio())

    result = notes.voice_note({})

    assert result == "Saved your voice note."
    files = list((tmp_path / "notes").glob("*.mp3"))
    assert len(files) == 1
    assert files[0].name.startswith("voice_note_")
    assert _is_mp3(files[0].read_bytes())


def test_voice_note_content_argument_is_ignored(monkeypatch, tmp_path) -> None:
    """Notes are audio: a 'content' argument must not create a text file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, _FakeAudio())

    result = notes.voice_note({"content": "Buy milk"})

    assert result == "Saved your voice note."
    notes_dir = tmp_path / "notes"
    assert len(list(notes_dir.glob("*.mp3"))) == 1
    assert not list(notes_dir.glob("*.txt"))


def test_voice_note_silence_not_saved(monkeypatch, tmp_path) -> None:
    """No capture produces a refusal and no file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, None)

    result = notes.voice_note({})

    assert "didn't hear" in result.lower()
    notes_dir = tmp_path / "notes"
    assert not notes_dir.exists() or not any(notes_dir.iterdir())


def test_voice_note_empty_audio_not_saved(monkeypatch, tmp_path) -> None:
    """An empty PCM buffer produces a refusal and no file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, _FakeAudio(pcm=b""))

    result = notes.voice_note({})

    assert "empty" in result.lower()
    notes_dir = tmp_path / "notes"
    assert not notes_dir.exists() or not any(notes_dir.iterdir())


def test_voice_note_mic_setup_failure(monkeypatch, tmp_path) -> None:
    """A microphone failure is reported without raising."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")

    def boom(recognizer):
        raise OSError("no mic")

    monkeypatch.setattr(notes, "MicrophoneSource", boom)
    result = notes.voice_note({})
    assert "couldn't record" in result.lower()


def test_voice_note_encode_failure_is_spoken(monkeypatch, tmp_path) -> None:
    """An encoder failure becomes a spoken error, never an exception."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, _FakeAudio())
    monkeypatch.setattr(
        notes, "_encode_mp3", lambda audio: (_ for _ in ()).throw(ValueError("bad"))
    )

    result = notes.voice_note({})

    assert "couldn't save" in result.lower()
    assert not (tmp_path / "notes").exists()


def test_encode_mp3_unsupported_sample_width() -> None:
    """Only 16-bit PCM is accepted by the LAME encoder helper."""
    with pytest.raises(ValueError):
        notes._encode_mp3(_FakeAudio(sample_width=1))


def test_encode_mp3_produces_frame_sync() -> None:
    """The real LAME encoder emits an MP3 frame from a small PCM buffer."""
    data = notes._encode_mp3(_FakeAudio())
    assert _is_mp3(data)


def test_two_notes_in_one_second_do_not_overwrite(monkeypatch, tmp_path) -> None:
    """A suffix prevents a same-second recording from overwriting another."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    _patch_mic(monkeypatch, _FakeAudio())
    monkeypatch.setattr(
        notes.datetime, "datetime", type(
            "_FrozenDatetime", (), {
                "now": staticmethod(lambda: type(
                    "_D", (), {"strftime": lambda self, fmt: "20261213_120000"}
                )())
            }
        )
    )

    assert notes.voice_note({}) == "Saved your voice note."
    assert notes.voice_note({}) == "Saved your voice note."

    files = sorted((tmp_path / "notes").glob("*.mp3"))
    assert [f.name for f in files] == [
        "voice_note_20261213_120000.mp3",
        "voice_note_20261213_120000_1.mp3",
    ]


# ---------------------------------------------------------------------------
# Step 12: microphone failures and hotkey cancellation
# ---------------------------------------------------------------------------

def test_voice_note_mic_capture_failure_says_mic_error(monkeypatch, tmp_path) -> None:
    """A dead microphone is reported distinctly from silence."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")

    class _DeadMic:
        last_capture_error = "Microphone error: unplugged"

        def capture_audio(self, listen_timeout=None, phrase_time_limit=None):
            return None

    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: _DeadMic())

    assert notes.voice_note({}) == config.MSG_MIC_ERROR


def test_voice_note_cancelled_after_sleep_is_not_saved(monkeypatch, tmp_path) -> None:
    """A note recorded after the hotkey stopped Jarvis is discarded."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")

    class _FakeStateMachine:
        def __init__(self):
            self.state = "processing"
            self.wake = 1

        def get_state(self):
            return self.state

        def get_wake_id(self):
            return self.wake

    sm = _FakeStateMachine()
    notes.configure(state_machine=sm)

    class _SleepingMic:
        def capture_audio(self, listen_timeout=None, phrase_time_limit=None):
            sm.state = "listening"
            sm.wake += 1
            return _FakeAudio()

    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: _SleepingMic())
    saved = []
    monkeypatch.setattr(
        notes, "_save_note", lambda audio: saved.append(audio) or "Saved"
    )

    try:
        result = notes.voice_note({})
    finally:
        notes.configure(state_machine=None)

    assert result == "Cancelled."
    assert saved == []
    notes_dir = tmp_path / "notes"
    assert not notes_dir.exists() or not any(notes_dir.iterdir())


# ---------------------------------------------------------------------------
# Packaging: the notes folder must resolve next to the exe when frozen
# ---------------------------------------------------------------------------

def test_notes_dir_next_to_executable_when_frozen(monkeypatch, tmp_path) -> None:
    """A PyInstaller build saves notes beside JARVIS.exe, not in _MEIPASS."""
    monkeypatch.setattr(notes.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        notes.sys, "executable", str(tmp_path / "JARVIS.exe")
    )

    assert notes._notes_dir() == tmp_path / "voice notes"


def test_notes_dir_next_to_project_when_not_frozen(monkeypatch) -> None:
    """Normal (source) runs keep notes in the project's voice notes folder."""
    monkeypatch.delattr(notes.sys, "frozen", raising=False)

    expected = (
        Path(notes.__file__).resolve().parent.parent.parent / "voice notes"
    )
    assert notes._notes_dir() == expected
