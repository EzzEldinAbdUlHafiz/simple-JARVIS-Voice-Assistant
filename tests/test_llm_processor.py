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


# ---------------------------------------------------------------------------
# Step 12: stale-plan and execution-guard hardening
# ---------------------------------------------------------------------------

def test_process_failure_clears_last_plan() -> None:
    """A failed LLM call must not leave the previous plan executable."""
    registry = _make_registry()
    provider = _FakeProvider(
        plan=Plan(
            speech="Opening Chrome.",
            steps=[{"tool": "open_app", "arguments": {"name": "chrome"}}],
        )
    )
    processor = LLMProcessor(provider=provider, registry=registry)

    assert processor.process("open chrome") == "Opening Chrome."
    assert processor.last_plan is not None

    provider.exc = RateLimitError()
    result = processor.process("open chrome")

    assert result == "I've reached my request limit. Try again later."
    assert processor.last_plan is None


def test_process_unexpected_provider_error_returns_invalid_message() -> None:
    """A provider bug is converted to a spoken line, not a crash."""
    import config

    registry = _make_registry()
    provider = _FakeProvider(exc=ValueError("provider exploded"))
    processor = LLMProcessor(provider=provider, registry=registry)

    assert processor.process("hello") == config.MSG_LLM_INVALID_RESPONSE
    assert processor.last_plan is None


class _FakeProcessor:
    """Minimal LLMProcessor stand-in for wrapper tests."""

    def __init__(self, line, plan, on_process=None):
        self.line = line
        self.last_plan = plan
        self.calls = []
        self._on_process = on_process

    def process(self, text):
        self.calls.append(text)
        if self._on_process is not None:
            self._on_process()
        return self.line

    def set_provider(self, provider):
        pass


class _FakeExecutor:
    """Minimal Executor stand-in for wrapper tests."""

    AWAITING = "awaiting"
    REFUSE_CANCELLED = "Cancelled. I won't do that."

    def __init__(self, decision="proceed", results=None):
        self.decision = decision
        self.results = ["Done"] if results is None else results
        self.authorized = []
        self.executed = []
        self.cancelled = 0
        self.resolved = []

    def authorize(self, steps):
        self.authorized.append(steps)
        return self.decision

    def execute_steps(self, steps):
        self.executed.append(steps)
        return self.results

    def cancel_confirmation(self):
        self.cancelled += 1

    def resolve_and_proceed(self, answer, steps, speech_line):
        self.resolved.append((answer, steps, speech_line))
        return "Resolved"


def _processing_state_machine():
    from core.state_machine import State, StateMachine

    sm = StateMachine()
    sm.transition(State.PROCESSING, "test")
    return sm


def test_wrapper_executes_plan_with_empty_speech() -> None:
    """A valid plan with no speech still goes through authorize/execute."""
    from main import _LlmWithExecutor

    plan = Plan(
        speech="",
        steps=[{"tool": "open_app", "arguments": {"name": "chrome"}}],
    )
    processor = _FakeProcessor(line=None, plan=plan)
    executor = _FakeExecutor(results=["Opened chrome"])
    wrapper = _LlmWithExecutor(processor, executor, _processing_state_machine())

    assert wrapper.process("open chrome") == "Opened chrome"
    assert executor.authorized == [plan.steps]
    assert executor.executed == [plan.steps]


def test_wrapper_does_not_execute_after_sleep() -> None:
    """A hotkey sleep during the LLM call prevents authorize/execute."""
    from core.state_machine import State
    from main import _LlmWithExecutor

    sm = _processing_state_machine()
    plan = Plan(speech="Opening.", steps=[{"tool": "open_app", "arguments": {"name": "x"}}])
    processor = _FakeProcessor(
        line="Opening.",
        plan=plan,
        on_process=lambda: sm.transition(State.SLEEPING, "hotkey"),
    )
    executor = _FakeExecutor()
    wrapper = _LlmWithExecutor(processor, executor, sm)

    assert wrapper.process("open chrome") is None
    assert executor.authorized == []
    assert executor.executed == []


def test_wrapper_normalizes_empty_results() -> None:
    """Empty handler results fall back to the speech line, or None."""
    from main import _LlmWithExecutor

    plan = Plan(speech="Opening Chrome.", steps=[{"tool": "open_app", "arguments": {"name": "x"}}])
    processor = _FakeProcessor(line="Opening Chrome.", plan=plan)
    executor = _FakeExecutor(results=[""])
    wrapper = _LlmWithExecutor(processor, executor, _processing_state_machine())

    assert wrapper.process("open chrome") == "Opening Chrome."

    processor.line = None
    wrapper = _LlmWithExecutor(processor, _FakeExecutor(results=[""]), _processing_state_machine())
    assert wrapper.process("open chrome") is None


def test_wrapper_cancel_pending_clears_plan() -> None:
    """cancel_pending drops a plan awaiting confirmation."""
    from main import _LlmWithExecutor

    plan = Plan(speech="Sure?", steps=[{"tool": "close_app", "arguments": {"name": "x"}}])
    wrapper = _LlmWithExecutor(_FakeProcessor(None, plan), _FakeExecutor())
    wrapper._pending_plan = plan

    wrapper.cancel_pending()

    assert wrapper._pending_plan is None
