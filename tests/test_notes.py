"""Tests for core/tools/notes.py — voice note recording and saving."""

from core.listener import ResultKind

import core.tools.notes as notes


class _FakeResult:
    """A fake CommandResult with a kind, text, and error_detail."""

    def __init__(self, kind, text="", error_detail=""):
        self.kind = kind
        self.text = text
        self.error_detail = error_detail


class _FakeMic:
    """A fake MicrophoneSource whose get_command returns a fixed result."""

    def __init__(self, result):
        self.result = result

    def get_command(self):
        return self.result


def test_voice_note_saves_supplied_content(monkeypatch, tmp_path):
    """When content is supplied, it is saved to a timestamped file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    saved = notes.voice_note({"content": "Buy milk"})
    assert saved == "Saved your voice note."
    files = list((tmp_path / "notes").iterdir())
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8") == "Buy milk"


def test_voice_note_trims_at_stop(monkeypatch, tmp_path):
    """The word 'stop' and everything after it is trimmed."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    fake_result = _FakeResult(ResultKind.SPEECH, "Remember to call mom stop and more")
    fake_mic = _FakeMic(fake_result)
    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: fake_mic)
    notes.voice_note({})
    files = list((tmp_path / "notes").iterdir())
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8") == "Remember to call mom"


def test_voice_note_silence_not_saved(monkeypatch, tmp_path):
    """Silence produces a refusal and no file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    fake_result = _FakeResult(ResultKind.SILENCE)
    fake_mic = _FakeMic(fake_result)
    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: fake_mic)
    saved = notes.voice_note({})
    assert "didn't hear" in saved.lower()
    notes_dir = tmp_path / "notes"
    assert not notes_dir.exists() or not any(notes_dir.iterdir())


def test_voice_note_unintelligible_not_saved(monkeypatch, tmp_path):
    """Unintelligible speech produces a refusal and no file."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    fake_result = _FakeResult(ResultKind.UNINTELLIGIBLE)
    fake_mic = _FakeMic(fake_result)
    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: fake_mic)
    saved = notes.voice_note({})
    assert "couldn't make" in saved.lower()
    notes_dir = tmp_path / "notes"
    assert not notes_dir.exists() or not any(notes_dir.iterdir())


def test_voice_note_empty_after_stop(monkeypatch, tmp_path):
    """A note that is only the word 'stop' reports empty."""
    monkeypatch.setattr(notes, "NOTES_DIR", tmp_path / "notes")
    fake_result = _FakeResult(ResultKind.SPEECH, "stop")
    fake_mic = _FakeMic(fake_result)
    monkeypatch.setattr(notes, "MicrophoneSource", lambda r: fake_mic)
    saved = notes.voice_note({})
    assert "empty" in saved.lower()
