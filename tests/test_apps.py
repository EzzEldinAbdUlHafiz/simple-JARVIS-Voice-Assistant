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
