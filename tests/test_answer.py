"""Tests for core/tools/answer.py — LLM-backed question answering."""

import core.tools.answer as answer


class _FakeModel:
    """A fake GenerativeModel whose generate_content returns a fixed text."""

    def __init__(self, *a, **k):
        pass

    def generate_content(self, *a, **k):
        class _Response:
            text = "The capital of France is Paris."

        return _Response()


def test_answer_requires_question():
    """answer with no question refuses."""
    result = answer.answer({})
    assert result.startswith("Refused")


def test_answer_returns_llm_response(monkeypatch):
    """answer returns the LLM's one-or-two-sentence response."""
    monkeypatch.setattr(answer.genai, "GenerativeModel", _FakeModel)
    result = answer.answer({"question": "What is the capital of France?"})
    assert result == "The capital of France is Paris."


def test_answer_missing_key(monkeypatch):
    """With no API key, answer returns a clear message."""
    monkeypatch.setattr(answer, "get_key", lambda: None)
    result = answer.answer({"question": "Hello?"})
    assert "API key" in result
