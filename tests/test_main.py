"""Tests for main.py startup helpers (no HUD, no hotkey registration)."""

import logging
import queue
import types

import config
from core.feedback import NullFeedback
from core.settings import Settings
import main as main_module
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


# ---------------------------------------------------------------------------
# Step 12: full startup/shutdown wiring smoke test (no audio, no Tk mainloop)
# ---------------------------------------------------------------------------

class _FakeRoot:
    """Minimal Tk root: records after() callbacks and can run them once."""

    def __init__(self):
        self._callbacks = []
        self.report_callback_exception = None

    def after(self, delay, callback):
        self._callbacks.append(callback)

    def run_pending(self):
        callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            callback()


class _FakeHUD:
    """HUD stand-in that runs startup once and then closes itself."""

    instances = []

    def __init__(self, event_queue):
        self.event_queue = event_queue
        self.answer_queue = queue.Queue()
        self.root = _FakeRoot()
        self.on_close = None
        self.on_settings = None
        self.labels = []
        self.shown = False
        _FakeHUD.instances.append(self)

    def set_hotkey_label(self, text):
        self.labels.append(text)

    def show(self):
        self.shown = True

    def run(self):
        self.root.run_pending()
        if self.on_close is not None:
            self.on_close()


class _FakeWizard:
    def __init__(self, *args, **kwargs):
        self.closed = False

    def is_first_run(self):
        return False

    def run_wizard(self):
        pass

    def close(self):
        self.closed = True

    def open_settings(self):
        pass

    def session_self_check(self, hotkey_registered=True):
        return {}

    def show_self_check(self, results):
        pass

    def show_hotkey_registration_error(self, exc):
        pass

    def show_startup_error(self, message):
        pass


class _FakeLoop:
    def __init__(self, *args, **kwargs):
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self, timeout=5.0):
        self.stopped = True


def test_main_starts_and_shuts_down_without_wiring_errors(monkeypatch):
    """main() constructs every service with valid arguments and closes cleanly.

    Regression test for a startup crash where main passed ``log=`` to a
    constructor that expects ``logger=``: the pytest suite passed, but the
    app raised TypeError before the HUD appeared.
    """
    settings = Settings()

    class _Store:
        def load(self):
            return settings

        def save(self, value):
            return True

    registered = {}

    def _register(sm, store, preferred):
        registered["hotkey"] = preferred
        return preferred

    monkeypatch.setattr(
        main_module,
        "_parse_args",
        lambda: types.SimpleNamespace(session=True),
    )
    monkeypatch.setattr(main_module, "HUD", _FakeHUD)
    monkeypatch.setattr(main_module, "SetupWizard", _FakeWizard)
    monkeypatch.setattr(main_module, "ListeningLoop", _FakeLoop)
    monkeypatch.setattr(main_module, "SettingsStore", lambda path: _Store())
    monkeypatch.setattr(
        main_module, "Logger", lambda log_path: logging.getLogger("test-main")
    )
    monkeypatch.setattr(main_module, "GoogleRecognizer", lambda: object())
    monkeypatch.setattr(
        main_module, "MicrophoneSource", lambda recognizer: object()
    )
    monkeypatch.setattr(
        main_module, "Feedback", lambda logger=None: NullFeedback()
    )
    monkeypatch.setattr(
        main_module,
        "_build_llm_provider",
        lambda registry, name=None: main_module._UnavailableProvider(),
    )
    monkeypatch.setattr(
        main_module, "_register_hotkey_with_fallback", _register
    )
    # Do not install global sys/threading/Tk hooks during the test.
    monkeypatch.setattr(
        main_module.CrashReporter, "install", lambda self, root=None: None
    )
    # Keep the module-level notes wiring out of other tests.
    monkeypatch.setattr(
        main_module.notes, "configure", lambda **kwargs: None
    )

    main_module.main()

    hud = _FakeHUD.instances[-1]
    assert registered["hotkey"] == settings.hotkey
    assert hud.shown is True
    assert hud.on_close is not None
    assert hud.on_settings is not None
