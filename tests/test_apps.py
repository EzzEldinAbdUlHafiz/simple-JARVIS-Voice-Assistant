"""Tests for core/tools/apps.py — pure logic and input validation."""

import types

import core.tools.apps as apps


def test_resolve_executable_unknown(monkeypatch):
    """An unknown friendly name resolves to None."""

    def _raise(*a, **k):
        raise FileNotFoundError("not found")

    monkeypatch.setattr(apps.subprocess, "Popen", _raise)
    monkeypatch.setattr(apps.os.path, "isfile", lambda p: False)
    assert apps._resolve_executable("no such app") is None


def test_open_app_requires_name():
    """open_app with no name refuses."""
    result = apps.open_app({})
    assert result.startswith("Refused")


def test_open_app_empty_name_refuses():
    """open_app with an empty name refuses."""
    result = apps.open_app({"name": ""})
    assert result.startswith("Refused")


def test_close_app_requires_name():
    """close_app with no name refuses."""
    result = apps.close_app({})
    assert result.startswith("Refused")


def test_close_app_empty_name_refuses():
    """close_app with an empty name refuses."""
    result = apps.close_app({"name": ""})
    assert result.startswith("Refused")


def test_apps_module_has_handlers():
    """The expected handler functions exist."""
    assert callable(apps.open_app)
    assert callable(apps.close_app)


# ---------------------------------------------------------------------------
# Step 12: existing-window focus is case-insensitive and never duplicates
# ---------------------------------------------------------------------------

class _FakeWindow:
    def __init__(self, focus_error=None):
        self._focus_error = focus_error
        self.focused = False

    def set_focus(self):
        if self._focus_error is not None:
            raise self._focus_error
        self.focused = True


class _FakeApp:
    def __init__(self, window):
        self._window = window

    def top_window(self):
        return self._window


def test_open_app_focuses_existing_window_without_launching(monkeypatch):
    """An already-running app is focused; no duplicate process is launched."""
    window = _FakeWindow()
    launched = []
    monkeypatch.setattr(apps, "_resolve_executable", lambda name: "notepad.exe")
    monkeypatch.setattr(apps, "connect_window", lambda name, timeout=2.0: _FakeApp(window))
    monkeypatch.setattr(apps.subprocess, "Popen", lambda args: launched.append(args))

    result = apps.open_app({"name": "notepad"})

    assert "already open" in result.lower()
    assert "brought it to the front" in result.lower()
    assert window.focused is True
    assert launched == []


def test_open_app_focus_failure_does_not_launch_duplicate(monkeypatch):
    """If focusing fails, report it instead of opening a second window."""
    window = _FakeWindow(focus_error=RuntimeError("focus refused"))
    launched = []
    monkeypatch.setattr(apps, "_resolve_executable", lambda name: "notepad.exe")
    monkeypatch.setattr(apps, "connect_window", lambda name, timeout=2.0: _FakeApp(window))
    monkeypatch.setattr(apps.subprocess, "Popen", lambda args: launched.append(args))

    result = apps.open_app({"name": "notepad"})

    assert "already open" in result.lower()
    assert "couldn't bring" in result.lower()
    assert launched == []
