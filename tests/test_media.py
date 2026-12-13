"""Tests for core/tools/media.py — media key presses via pyautogui."""

import core.tools.media as media


def test_media_play_presses_playpause(monkeypatch):
    """'play' maps to the playpause media key."""
    pressed = []
    monkeypatch.setattr("pyautogui.press", lambda key: pressed.append(key))
    result = media.media_control({"action": "play"})
    assert pressed == ["playpause"]
    assert "play" in result.lower()


def test_media_pause_presses_playpause(monkeypatch):
    """'pause' also maps to the playpause media key."""
    pressed = []
    monkeypatch.setattr("pyautogui.press", lambda key: pressed.append(key))
    result = media.media_control({"action": "pause"})
    assert pressed == ["playpause"]
    assert "pause" in result.lower()


def test_media_next_presses_nexttrack(monkeypatch):
    """'next' maps to the nexttrack media key."""
    pressed = []
    monkeypatch.setattr("pyautogui.press", lambda key: pressed.append(key))
    result = media.media_control({"action": "next"})
    assert pressed == ["nexttrack"]


def test_media_previous_presses_prevtrack(monkeypatch):
    """'previous' maps to the prevtrack media key."""
    pressed = []
    monkeypatch.setattr("pyautogui.press", lambda key: pressed.append(key))
    result = media.media_control({"action": "previous"})
    assert pressed == ["prevtrack"]


def test_media_requires_action():
    """media_control with no action refuses."""
    result = media.media_control({})
    assert result.startswith("Refused")


def test_media_unknown_action_refuses(monkeypatch):
    """An unknown action refuses and never presses a key."""
    pressed = []
    monkeypatch.setattr("pyautogui.press", lambda key: pressed.append(key))
    result = media.media_control({"action": "shuffle"})
    assert result.startswith("Refused")
    assert pressed == []
