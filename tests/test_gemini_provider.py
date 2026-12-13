"""Unit tests for the Gemini provider (mocked, no network)."""

import json
from unittest.mock import patch, MagicMock

import pytest

from core.llm.gemini import GeminiProvider
from core.llm.exceptions import (
    BadKeyError,
    InvalidResponseError,
    MissingKeyError,
    ModelError,
    NetworkError,
    RateLimitError,
    TimeoutError,
)
from core.tools.registry import Registry, Tool


def _make_provider(registry=None):
    """Build a GeminiProvider with an optional registry."""
    return GeminiProvider(registry=registry or Registry())


def _patch_key(return_value):
    """Patch get_key where it's bound in the gemini module namespace."""
    return patch("core.llm.gemini.get_key", return_value=return_value)


def _mock_model(response_text: str, exc: Exception | None = None):
    """Return a patched GenerativeModel whose generate_content returns text or raises."""
    model = MagicMock()
    if exc is not None:
        model.generate_content.side_effect = exc
    else:
        mock_response = MagicMock()
        mock_response.text = response_text
        model.generate_content.return_value = mock_response
    return model


def test_valid_plan_returns_speech_and_steps() -> None:
    """A valid Gemini JSON response is parsed into a Plan."""
    registry = Registry()
    registry.register(
        Tool(
            name="open_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Open an app",
            handler=lambda args: None,
        )
    )
    registry.register(
        Tool(
            name="web_search",
            schema={"properties": {"query": {"type": "str"}}, "required": ["query"]},
            description="Search the web",
            handler=lambda args: None,
        )
    )
    payload = {
        "speech": "Opening Chrome and searching YouTube.",
        "steps": [
            {"tool": "open_app", "arguments": {"name": "chrome"}},
            {"tool": "web_search", "arguments": {"query": "youtube"}},
        ],
    }
    model = _mock_model(json.dumps(payload))

    with _patch_key("fake-key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider(registry)
        plan = provider.interpret("open chrome and search youtube")

    assert plan.speech == "Opening Chrome and searching YouTube."
    assert len(plan.steps) == 2
    assert plan.steps[0] == {"tool": "open_app", "arguments": {"name": "chrome"}}
    assert plan.steps[1] == {"tool": "web_search", "arguments": {"query": "youtube"}}
    assert plan.latency_ms >= 0
    assert plan.raw_output == json.dumps(payload)


def test_missing_key_raises() -> None:
    """No stored API key raises MissingKeyError."""
    with _patch_key(None):
        provider = _make_provider()
        with pytest.raises(MissingKeyError):
            provider.interpret("hello")


def test_bad_key_raises() -> None:
    """A 403/PermissionDenied from Gemini raises BadKeyError."""
    from google.api_core.exceptions import PermissionDenied

    model = _mock_model("", exc=PermissionDenied("invalid credentials"))
    with _patch_key("bad-key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(BadKeyError):
            provider.interpret("hello")


def test_rate_limit_raises() -> None:
    """A 429/TooManyRequests from Gemini raises RateLimitError."""
    from google.api_core.exceptions import TooManyRequests

    model = _mock_model("", exc=TooManyRequests("quota exceeded"))
    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(RateLimitError):
            provider.interpret("hello")


def test_timeout_raises() -> None:
    """A deadline exceeded from Gemini raises TimeoutError."""
    from google.api_core.exceptions import DeadlineExceeded

    model = _mock_model("", exc=DeadlineExceeded("deadline exceeded"))
    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(TimeoutError):
            provider.interpret("hello")


def test_model_not_found_raises() -> None:
    """A 404 model-not-found from Gemini raises ModelError."""
    from google.api_core.exceptions import NotFound

    model = _mock_model("", exc=NotFound("models/gemini-1.5-flash is not found"))
    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(ModelError):
            provider.interpret("hello")


def test_network_error_raises() -> None:
    """A connection error raises NetworkError."""
    model = _mock_model("", exc=ConnectionError("network down"))
    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(NetworkError):
            provider.interpret("hello")


def test_malformed_json_raises() -> None:
    """Non-JSON output raises InvalidResponseError."""
    model = _mock_model("this is not json {{{")
    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        with pytest.raises(InvalidResponseError):
            provider.interpret("hello")


def test_unknown_tool_rejected() -> None:
    """Valid JSON with an unknown tool is rejected during validation."""
    registry = Registry()
    # Register only open_app; response uses an unknown tool.
    registry.register(
        Tool(
            name="open_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Open an app",
            handler=lambda args: None,
        )
    )
    payload = {
        "speech": "Deleting files.",
        "steps": [{"tool": "delete_everything", "arguments": {}}],
    }
    model = _mock_model(json.dumps(payload))

    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider(registry)
        with pytest.raises(InvalidResponseError) as exc_info:
            provider.interpret("delete everything")

    assert "unknown tool" in str(exc_info.value).lower()


def test_wrong_argument_type_rejected() -> None:
    """Valid JSON with wrong argument types is rejected."""
    registry = Registry()
    registry.register(
        Tool(
            name="set_volume",
            schema={"properties": {"percentage": {"type": "int"}}, "required": ["percentage"]},
            description="Set volume",
            handler=lambda args: None,
        )
    )
    payload = {
        "speech": "Setting volume.",
        "steps": [{"tool": "set_volume", "arguments": {"percentage": "loud"}}],
    }
    model = _mock_model(json.dumps(payload))

    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider(registry)
        with pytest.raises(InvalidResponseError):
            provider.interpret("set volume to loud")


def test_markdown_fences_stripped() -> None:
    """Accidental markdown fences around JSON are stripped before parsing."""
    payload = {
        "speech": "Hello.",
        "steps": [],
    }
    wrapped = f"```json\n{json.dumps(payload)}\n```"
    model = _mock_model(wrapped)

    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        plan = provider.interpret("hello")

    assert plan.speech == "Hello."
    assert plan.steps == []


def test_empty_text_returns_plan() -> None:
    """Empty recognised text still returns a Plan (empty steps)."""
    payload = {"speech": "I didn't catch that.", "steps": []}
    model = _mock_model(json.dumps(payload))

    with _patch_key("key"), \
         patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        provider = _make_provider()
        plan = provider.interpret("")

    assert plan.speech == "I didn't catch that."
    assert plan.steps == []


# ---------------------------------------------------------------------------
# Step 11: API key test helper (setup wizard / session self-check)
# ---------------------------------------------------------------------------

from core.llm.gemini import test_api_key as verify_api_key  # noqa: E402


def test_verify_api_key_success() -> None:
    """A working key returns (True, a positive message)."""
    model = _mock_model("OK")
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key("good-key")

    assert ok is True
    assert "works" in message.lower()


def test_verify_api_key_empty_key() -> None:
    """An empty/whitespace key fails without any network call."""
    for key in ("", "   "):
        ok, message = verify_api_key(key)
        assert ok is False
        assert "No API key" in message


def test_verify_api_key_bad_key() -> None:
    """PermissionDenied maps to the bad-key spoken message."""
    from google.api_core.exceptions import PermissionDenied

    model = _mock_model("", exc=PermissionDenied("API key not valid"))
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key("supersecret123")

    assert ok is False
    assert message == "My API key is not valid."


def test_verify_api_key_rate_limit() -> None:
    """TooManyRequests maps to the rate-limit spoken message."""
    from google.api_core.exceptions import TooManyRequests

    model = _mock_model("", exc=TooManyRequests("quota"))
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key("key")

    assert ok is False
    assert message == "I've reached my request limit. Try again later."


def test_verify_api_key_model_not_found() -> None:
    """A 404 model-not-found maps to the model-error spoken message."""
    from google.api_core.exceptions import NotFound

    model = _mock_model("", exc=NotFound("models/nope is not found"))
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key("key")

    assert ok is False
    assert message == "My model is not available. Try again later."


def test_verify_api_key_timeout() -> None:
    """DeadlineExceeded maps to the timeout spoken message."""
    from google.api_core.exceptions import DeadlineExceeded

    model = _mock_model("", exc=DeadlineExceeded("deadline"))
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key("key")

    assert ok is False
    assert message == "I couldn't reach my brain in time. Try again."


def test_verify_api_key_never_leaks_the_key() -> None:
    """The key never appears in the returned message."""
    from google.api_core.exceptions import PermissionDenied

    secret = "supersecret-do-not-leak-123"
    model = _mock_model("", exc=PermissionDenied(f"API key {secret} not valid"))
    with patch("google.generativeai.configure"), \
         patch("google.generativeai.GenerativeModel", return_value=model):
        ok, message = verify_api_key(secret)

    assert secret not in message
