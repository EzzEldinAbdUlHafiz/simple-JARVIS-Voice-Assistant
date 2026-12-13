"""Unit tests for ui/setup_wizard.py (pure logic, no GUI)."""

import pytest

import config
from core.listener import CommandResult, ResultKind
from core.settings import Settings, SettingsStore
from ui.setup_wizard import SetupWizard


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class _FakeMic:
    """Returns a canned CommandResult from get_command()."""

    def __init__(self, result: CommandResult | None = None) -> None:
        self.result = result
        self.calls = 0

    def get_command(self, listen_timeout=None, phrase_time_limit=None):
        self.calls += 1
        return self.result


class _FakeStateMachine:
    def __init__(self, registered: bool = True) -> None:
        self._registered = registered

    def is_hotkey_registered(self) -> bool:
        return self._registered

    def get_state(self):
        from core.state_machine import State

        return State.SLEEPING


class _FakeStore:
    """In-memory stand-in for SettingsStore."""

    def __init__(self) -> None:
        self.saved: list[Settings] = []

    def load(self) -> Settings:
        return Settings()

    def save(self, settings: Settings) -> bool:
        self.saved.append(settings)
        return True


def _wizard(tmp_path, **kwargs) -> SetupWizard:
    """Build a SetupWizard with test doubles and a passing key tester."""
    defaults = dict(
        hud=None,
        mic=None,
        feedback=None,
        state_machine=_FakeStateMachine(),
        settings_store=_FakeStore(),
        key_tester=lambda key: (bool(key), "API key works."),
    )
    defaults.update(kwargs)
    return SetupWizard(**defaults)


# ---------------------------------------------------------------------------
# First-run detection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "has_key,has_calibration,expected",
    [
        (False, False, True),
        (False, True, True),
        (True, False, True),
        (True, True, False),
    ],
)
def test_is_first_run_combinations(
    tmp_path, monkeypatch, has_key, has_calibration, expected
) -> None:
    """First run = no saved key OR no calibration file."""
    monkeypatch.setattr(
        "core.secrets.get_key", lambda: "stored-key" if has_key else None
    )
    calibration = tmp_path / "calibration.json"
    if has_calibration:
        calibration.write_text('{"energy_threshold": 300}', encoding="utf-8")
    monkeypatch.setattr(config, "CALIBRATION_PATH", calibration)

    wizard = _wizard(tmp_path)
    assert wizard.is_first_run() is expected


def test_is_first_run_survives_keyring_error(tmp_path, monkeypatch) -> None:
    """A keyring failure is treated as 'no key' (first run), not a crash."""

    def boom():
        raise RuntimeError("keyring backend unavailable")

    monkeypatch.setattr("core.secrets.get_key", boom)
    calibration = tmp_path / "calibration.json"
    calibration.write_text('{"energy_threshold": 300}', encoding="utf-8")
    monkeypatch.setattr(config, "CALIBRATION_PATH", calibration)

    assert _wizard(tmp_path).is_first_run() is True


# ---------------------------------------------------------------------------
# Session self-check
# ---------------------------------------------------------------------------

def test_self_check_all_pass(tmp_path) -> None:
    mic = _FakeMic(
        CommandResult(kind=ResultKind.SPEECH, text="hello there")
    )
    wizard = _wizard(tmp_path, mic=mic, state_machine=_FakeStateMachine(True))
    results = wizard.session_self_check()

    assert results["key"]["ok"] is True
    assert results["mic"]["ok"] is True
    assert "hello there" in results["mic"]["detail"]
    assert results["hotkey"]["ok"] is True


def test_self_check_key_failure(tmp_path) -> None:
    wizard = _wizard(
        tmp_path,
        key_tester=lambda key: (False, "My API key is not valid."),
    )
    results = wizard.session_self_check()
    assert results["key"]["ok"] is False
    assert results["key"]["detail"] == "My API key is not valid."


def test_self_check_missing_key(tmp_path) -> None:
    """An empty stored key fails the key check."""
    wizard = _wizard(tmp_path, key_tester=lambda key: (False, "No API key was entered."))
    results = wizard.session_self_check()
    assert results["key"]["ok"] is False


@pytest.mark.parametrize(
    "kind,expected_ok",
    [
        (ResultKind.SPEECH, True),
        (ResultKind.SILENCE, False),
        (ResultKind.UNINTELLIGIBLE, False),
        (ResultKind.SERVICE_FAILURE, False),
        (ResultKind.MIC_ERROR, False),
    ],
)
def test_self_check_mic_kinds(tmp_path, kind, expected_ok) -> None:
    mic = _FakeMic(CommandResult(kind=kind, text="hi" if kind is ResultKind.SPEECH else ""))
    wizard = _wizard(tmp_path, mic=mic)
    results = wizard.session_self_check()
    assert results["mic"]["ok"] is expected_ok
    assert results["mic"]["detail"]


def test_self_check_hotkey_not_registered(tmp_path) -> None:
    mic = _FakeMic(CommandResult(kind=ResultKind.SPEECH, text="hi"))
    wizard = _wizard(tmp_path, mic=mic, state_machine=_FakeStateMachine(False))
    results = wizard.session_self_check()
    assert results["hotkey"]["ok"] is False


def test_self_check_hotkey_override_arg(tmp_path) -> None:
    mic = _FakeMic(CommandResult(kind=ResultKind.SPEECH, text="hi"))
    wizard = _wizard(tmp_path, mic=mic, state_machine=_FakeStateMachine(False))
    results = wizard.session_self_check(hotkey_registered=True)
    assert results["hotkey"]["ok"] is True


def test_self_check_never_raises_on_mic_crash(tmp_path) -> None:
    class _CrashingMic:
        def get_command(self, **kwargs):
            raise OSError("device gone")

    wizard = _wizard(tmp_path, mic=_CrashingMic())
    results = wizard.session_self_check()
    assert results["mic"]["ok"] is False
    assert results["mic"]["detail"]


# ---------------------------------------------------------------------------
# Settings application helpers
# ---------------------------------------------------------------------------

def test_hotkey_choice_persisted_via_store(tmp_path) -> None:
    """The wizard's hotkey save goes through the settings store."""
    store = _FakeStore()
    wizard = _wizard(tmp_path, settings_store=store)
    assert wizard.save_hotkey("ctrl+shift+j") is True
    assert store.saved[0].hotkey == "ctrl+shift+j"
    # The provider is preserved, not overwritten.
    assert store.saved[0].llm_provider == "gemini"


def test_settings_store_rejects_nim_roundtrip(tmp_path) -> None:
    """Persisting NIM through a real store reads back as gemini."""
    store = SettingsStore(tmp_path / "settings.json")
    store.save(Settings(hotkey="ctrl+alt+j", llm_provider="nim"))
    assert store.load().llm_provider == "gemini"


# ---------------------------------------------------------------------------
# Keyring integration (read-only — never touch the user's real key)
# ---------------------------------------------------------------------------

def test_get_key_read_only_does_not_raise() -> None:
    """get_key() returns None or a string on the real backend, never raises."""
    from core import secrets as core_secrets

    value = core_secrets.get_key()
    assert value is None or isinstance(value, str)
