"""Unit tests for core/settings.py (persistence, defaults, atomic save)."""

import json

import pytest

import config
from core.settings import Settings, SettingsStore


def _store(tmp_path) -> SettingsStore:
    return SettingsStore(tmp_path / "settings.json")


def test_missing_file_returns_defaults(tmp_path) -> None:
    """A missing settings file yields safe defaults."""
    settings = _store(tmp_path).load()
    assert settings.hotkey == config.DEFAULT_HOTKEY
    assert settings.llm_provider == "gemini"


def test_roundtrip_save_load(tmp_path) -> None:
    """Save then load returns the same values."""
    store = _store(tmp_path)
    assert store.save(Settings(hotkey="ctrl+shift+j", llm_provider="gemini")) is True
    settings = store.load()
    assert settings.hotkey == "ctrl+shift+j"
    assert settings.llm_provider == "gemini"


def test_corrupt_json_returns_defaults(tmp_path) -> None:
    """Corrupt JSON falls back to defaults instead of raising."""
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    settings = SettingsStore(path).load()
    assert settings.hotkey == config.DEFAULT_HOTKEY
    assert settings.llm_provider == "gemini"


def test_non_object_json_returns_defaults(tmp_path) -> None:
    """A JSON array instead of an object falls back to defaults."""
    path = tmp_path / "settings.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    settings = SettingsStore(path).load()
    assert isinstance(settings, Settings)
    assert settings.llm_provider == "gemini"


def test_blank_hotkey_falls_back_to_default(tmp_path) -> None:
    """A whitespace-only hotkey is ignored."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hotkey": "   "}), encoding="utf-8")
    assert SettingsStore(path).load().hotkey == config.DEFAULT_HOTKEY


def test_non_string_hotkey_falls_back_to_default(tmp_path) -> None:
    """A non-string hotkey is ignored."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hotkey": 123}), encoding="utf-8")
    assert SettingsStore(path).load().hotkey == config.DEFAULT_HOTKEY


def test_nim_provider_coerced_to_gemini(tmp_path) -> None:
    """NIM is a stub; a stale 'nim' value must not break startup."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"llm_provider": "nim"}), encoding="utf-8")
    assert SettingsStore(path).load().llm_provider == "gemini"


def test_unknown_provider_coerced_to_gemini(tmp_path) -> None:
    """An unknown provider name falls back to gemini."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"llm_provider": "claude"}), encoding="utf-8")
    assert SettingsStore(path).load().llm_provider == "gemini"


def test_save_creates_parent_directories(tmp_path) -> None:
    """save() creates missing parent directories."""
    path = tmp_path / "sub" / "dir" / "settings.json"
    store = SettingsStore(path)
    assert store.save(Settings()) is True
    assert path.exists()


def test_save_leaves_no_temp_files(tmp_path) -> None:
    """Atomic save cleans up its temporary file."""
    store = _store(tmp_path)
    store.save(Settings())
    leftovers = [f for f in tmp_path.iterdir() if f.suffix == ".tmp"]
    assert leftovers == []


def test_save_failure_returns_false(tmp_path, monkeypatch) -> None:
    """A failed replace returns False and never raises."""

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("core.settings.os.replace", boom)
    store = _store(tmp_path)
    assert store.save(Settings()) is False


def test_save_failure_leaves_existing_file_intact(tmp_path, monkeypatch) -> None:
    """A failed save never corrupts a previous good settings file."""
    store = _store(tmp_path)
    store.save(Settings(hotkey="ctrl+alt+j"))

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("core.settings.os.replace", boom)
    store.save(Settings(hotkey="ctrl+shift+j"))

    monkeypatch.undo()
    assert store.load().hotkey == "ctrl+alt+j"


def test_default_hotkey_is_in_alternatives() -> None:
    """The default hotkey is always among the offered alternatives."""
    assert config.DEFAULT_HOTKEY in config.HOTKEY_ALTERNATIVES
    for hk in config.HOTKEY_ALTERNATIVES:
        assert hk == hk.lower().strip()
        assert hk
