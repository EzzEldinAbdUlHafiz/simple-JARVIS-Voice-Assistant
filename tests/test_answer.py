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


# ---------------------------------------------------------------------------
# Step 12: distinct spoken messages for LLM failures
# ---------------------------------------------------------------------------

import config


class _FailingModel:
    """GenerativeModel stand-in that raises a chosen exception."""

    exc = None

    def __init__(self, *a, **k):
        pass

    def generate_content(self, *a, **k):
        raise self.exc


def _answer_with_failure(monkeypatch, exc):
    monkeypatch.setattr(answer, "get_key", lambda: "test-key")
    failing = type("_Model", (_FailingModel,), {"exc": exc})
    monkeypatch.setattr(answer.genai, "GenerativeModel", failing)
    return answer.answer({"question": "Hello?"})


def test_answer_bad_key_message(monkeypatch):
    """A permission error speaks the invalid-key line."""
    from google.api_core.exceptions import PermissionDenied

    assert _answer_with_failure(monkeypatch, PermissionDenied("denied")) == config.MSG_LLM_BAD_KEY


def test_answer_rate_limit_message(monkeypatch):
    """A 429 speaks the rate-limit line."""
    from google.api_core.exceptions import TooManyRequests

    assert _answer_with_failure(monkeypatch, TooManyRequests("slow down")) == config.MSG_LLM_RATE_LIMIT


def test_answer_network_message(monkeypatch):
    """A connection failure speaks the no-internet line."""
    assert _answer_with_failure(monkeypatch, ConnectionError("offline")) == config.MSG_LLM_NETWORK


def test_answer_generic_failure_is_not_raw(monkeypatch):
    """An unknown exception is classified, not spoken as a raw traceback."""
    result = _answer_with_failure(monkeypatch, RuntimeError("secret detail"))
    assert result == config.MSG_LLM_NETWORK
    assert "secret detail" not in result


def test_answer_empty_response_message(monkeypatch):
    """An empty model response speaks the invalid-response line."""
    monkeypatch.setattr(answer, "get_key", lambda: "test-key")
    monkeypatch.setattr(answer.genai, "GenerativeModel", _FakeModel)
    # Override the fake response text with an empty string.
    original = _FakeModel.generate_content

    def _empty(self, *a, **k):
        response = original(self, *a, **k)
        response.text = ""
        return response

    monkeypatch.setattr(_FakeModel, "generate_content", _empty, raising=False)
    try:
        result = answer.answer({"question": "Hello?"})
    finally:
        monkeypatch.setattr(_FakeModel, "generate_content", original, raising=False)

    assert result == config.MSG_LLM_INVALID_RESPONSE
