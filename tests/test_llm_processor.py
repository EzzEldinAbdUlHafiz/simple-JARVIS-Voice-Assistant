"""Unit tests for the LLM processor (mocked provider, no network)."""

from core.llm.base import Plan
from core.llm.processor import LLMProcessor
from core.llm.exceptions import MissingKeyError, RateLimitError
from core.tools.registry import Registry, Tool


class _FakeProvider:
    """A fake LLM provider that returns a canned Plan or raises."""

    def __init__(self, plan=None, exc=None):
        self.plan = plan
        self.exc = exc
        self.calls = []

    def interpret(self, text: str) -> Plan:
        self.calls.append(text)
        if self.exc is not None:
            raise self.exc
        return self.plan


def _make_registry() -> Registry:
    registry = Registry()
    registry.register(
        Tool(
            name="open_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Open an app",
            handler=lambda args: None,
        )
    )
    return registry


def test_process_returns_speech_on_success() -> None:
    """A valid plan returns its speech string."""
    registry = _make_registry()
    provider = _FakeProvider(
        plan=Plan(speech="Opening Chrome.", steps=[{"tool": "open_app", "arguments": {"name": "chrome"}}])
    )
    processor = LLMProcessor(provider=provider, registry=registry)
    result = processor.process("open chrome")
    assert result == "Opening Chrome."
    assert provider.calls == ["open chrome"]


def test_process_returns_none_when_empty_speech() -> None:
    """A plan with empty speech returns None (nothing to speak)."""
    registry = _make_registry()
    provider = _FakeProvider(plan=Plan(speech="", steps=[]))
    processor = LLMProcessor(provider=provider, registry=registry)
    result = processor.process("unrecognised command")
    assert result is None


def test_process_missing_key_returns_spoken_message() -> None:
    """MissingKeyError is converted to its spoken message."""
    registry = _make_registry()
    provider = _FakeProvider(exc=MissingKeyError())
    processor = LLMProcessor(provider=provider, registry=registry)
    result = processor.process("hello")
    assert result == "I need an API key before I can answer."


def test_process_rate_limit_returns_spoken_message() -> None:
    """RateLimitError is converted to its spoken message."""
    registry = _make_registry()
    provider = _FakeProvider(exc=RateLimitError())
    processor = LLMProcessor(provider=provider, registry=registry)
    result = processor.process("hello")
    assert result == "I've reached my request limit. Try again later."


def test_process_rejected_plan_returns_invalid_message() -> None:
    """A plan with an unknown tool returns the invalid-response message."""
    registry = _make_registry()  # only open_app registered
    provider = _FakeProvider(
        plan=Plan(
            speech="Deleting.",
            steps=[{"tool": "delete_file", "arguments": {}}],
        )
    )
    processor = LLMProcessor(provider=provider, registry=registry)
    result = processor.process("delete file")
    assert result == "I couldn't work that out. Try again."


def test_process_publishes_heard_to_hud() -> None:
    """On success, the recognised text is published to the HUD 'heard' line."""
    registry = _make_registry()
    provider = _FakeProvider(
        plan=Plan(speech="Opening Chrome.", steps=[{"tool": "open_app", "arguments": {"name": "chrome"}}])
    )
    published = []
    processor = LLMProcessor(
        provider=provider, registry=registry, publish=published.append
    )
    processor.process("open chrome")
    assert len(published) == 1
    event = published[0]
    assert event.slot == "heard"
    assert event.text == "open chrome"
    assert event.kind == "info"


# ---------------------------------------------------------------------------
# Step 11: live provider swap through the main.py wrapper
# ---------------------------------------------------------------------------

def test_llm_wrapper_set_provider_delegates() -> None:
    """_LlmWithExecutor.set_provider reaches the wrapped LLMProcessor."""
    from main import _LlmWithExecutor

    class _NewProvider:
        pass

    class _FakeProcessor:
        def __init__(self):
            self.provider = None

        def set_provider(self, provider):
            self.provider = provider

    processor = _FakeProcessor()
    wrapper = _LlmWithExecutor(processor, executor=None)
    new_provider = _NewProvider()
    wrapper.set_provider(new_provider)
    assert processor.provider is new_provider
