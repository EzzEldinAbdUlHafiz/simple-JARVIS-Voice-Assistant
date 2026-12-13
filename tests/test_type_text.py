"""Tests for core/tools/type_text.py — focus and type with pyautogui."""

import core.tools.type_text as type_text


def test_type_text_requires_text():
    """type_text with no text refuses."""
    result = type_text.type_text({})
    assert result.startswith("Refused")


def test_type_text_types_into_focused_window(monkeypatch):
    """Focus succeeds, delay applies, then pyautogui.write is called."""
    written = []
    monkeypatch.setattr(
        type_text, "_focus_target_window", lambda: "notepad"
    )
    monkeypatch.setattr("pyautogui.write", lambda text, **k: written.append(text))
    result = type_text.type_text({"text": "hello world"})
    assert written == ["hello world"]
    assert "Typed into notepad" in result


def test_type_text_cannot_focus_returns_error(monkeypatch):
    """When no target window can be focused, an error is returned."""
    monkeypatch.setattr(type_text, "_focus_target_window", lambda: None)
    result = type_text.type_text({"text": "hello"})
    assert result.startswith("Error")
