"""Tests for main.py startup helpers (no HUD, no hotkey registration)."""

import config
from core.settings import Settings
from main import _register_hotkey_with_fallback


class _FakeStateMachine:
    """Records registration attempts and fails for chosen keys."""

    def __init__(self, failing=()):
        self._failing = set(failing)
        self.registered = []

    def register_hotkey(self, hotkey):
        if hotkey in self._failing:
            raise RuntimeError(f"taken: {hotkey}")
        self.registered.append(hotkey)


class _FakeSettingsStore:
    """Settings store stub that records saves."""

    def __init__(self):
        self.saved = []

    def load(self):
        return Settings(hotkey="previous")

    def save(self, settings):
        self.saved.append(settings.hotkey)
        return True


def test_hotkey_preferred_succeeds_without_saving() -> None:
    """The configured hotkey is used and the settings file is untouched."""
    sm = _FakeStateMachine()
    store = _FakeSettingsStore()

    chosen = _register_hotkey_with_fallback(sm, store, "ctrl+alt+j")

    assert chosen == "ctrl+alt+j"
    assert sm.registered == ["ctrl+alt+j"]
    assert store.saved == []


def test_hotkey_falls_back_and_persists() -> None:
    """A taken hotkey falls back to the first working alternative."""
    sm = _FakeStateMachine(failing={"ctrl+alt+j"})
    store = _FakeSettingsStore()

    chosen = _register_hotkey_with_fallback(sm, store, "ctrl+alt+j")

    assert chosen == "ctrl+shift+j"
    assert sm.registered == ["ctrl+shift+j"]
    assert store.saved == ["ctrl+shift+j"]


def test_hotkey_all_fail_returns_none() -> None:
    """When every candidate is taken, startup receives None (no crash)."""
    candidates = ["ctrl+alt+j"] + list(config.HOTKEY_ALTERNATIVES)
    sm = _FakeStateMachine(failing=candidates)
    store = _FakeSettingsStore()

    assert _register_hotkey_with_fallback(sm, store, "ctrl+alt+j") is None
    assert store.saved == []
