"""Unit tests for Step 8 confirmation and executor (pure logic, no network)."""

import queue

from core.state_machine import StateMachine
from core.tools import apps
from core.tools.confirm import ConfirmationWait, match_answer
from core.tools.executor import Executor
from core.llm.base import Plan
from core.tools.registry import Registry, Tool


# ---------------------------------------------------------------------------
# Yes / No matcher
# ---------------------------------------------------------------------------

def test_match_yes_words():
    """Every yes word maps to 'yes'."""
    for word in ("yes", "yeah", "yep", "okay", "sure", "go ahead", "do it", "please do"):
        assert match_answer(word) == "yes", f"expected yes for {word!r}"


def test_match_no_words():
    """Every no word maps to 'no'."""
    for word in ("no", "nope", "cancel", "stop", "don't", "never mind"):
        assert match_answer(word) == "no", f"expected no for {word!r}"


def test_match_phrase_containing_yes():
    """Substring matching: a phrase containing a yes word matches yes."""
    assert match_answer("yeah, go ahead and do it") == "yes"


def test_match_phrase_containing_no():
    """Substring matching: a phrase containing a no word matches no."""
    assert match_answer("no, never mind") == "no"


def test_match_yes_takes_priority_over_no():
    """If both yes and no words appear, yes wins."""
    assert match_answer("yes no maybe") == "yes"


def test_match_unclear():
    """Unclear text returns None."""
    assert match_answer("maybe") is None
    assert match_answer("") is None
    assert match_answer(None) is None


# ---------------------------------------------------------------------------
# ConfirmationWait
# ---------------------------------------------------------------------------

def test_confirmation_wait_button_yes():
    """A 'yes' on the answer queue is returned immediately."""
    q = queue.Queue()
    q.put("yes")
    waiter = ConfirmationWait(answer_queue=q, timeout=10.0)
    assert waiter.wait() == "yes"


def test_confirmation_wait_button_no():
    """A 'no' on the answer queue is returned immediately."""
    q = queue.Queue()
    q.put("no")
    waiter = ConfirmationWait(answer_queue=q, timeout=10.0)
    assert waiter.wait() == "no"


def test_confirmation_wait_cancelled_is_no():
    """'cancelled' on the answer queue is treated as no."""
    q = queue.Queue()
    q.put("cancelled")
    waiter = ConfirmationWait(answer_queue=q, timeout=10.0)
    assert waiter.wait() == "no"


def test_confirmation_wait_voice_answer():
    """A supplied voice text is matched before polling the queue."""
    q = queue.Queue()  # empty; voice answer should win
    waiter = ConfirmationWait(
        answer_queue=q, match_answer=match_answer, timeout=10.0
    )
    assert waiter.wait(voice_text="yeah") == "yes"
    assert waiter.wait(voice_text="nope") == "no"
    assert waiter.wait(voice_text="maybe") == "timeout"


def test_confirmation_wait_timeout_is_no():
    """An empty queue with no voice text times out as 'no'."""
    q = queue.Queue()
    waiter = ConfirmationWait(answer_queue=q, match_answer=match_answer, timeout=0.1)
    assert waiter.wait() == "timeout"


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------

def _make_registry() -> Registry:
    """Registry with stub handlers matching the risk table tools."""
    registry = Registry()
    registry.register(
        Tool(
            name="open_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Open an app",
            handler=lambda args: f"Opened {args['name']}",
        )
    )
    registry.register(
        Tool(
            name="close_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Close an app",
            handler=lambda args: f"Closed {args['name']}",
        )
    )
    registry.register(
        Tool(
            name="set_volume",
            schema={"properties": {"percentage": {"type": "int"}}, "required": ["percentage"]},
            description="Set volume",
            handler=lambda args: f"Volume {args['percentage']}%",
        )
    )
    registry.register(
        Tool(
            name="get_time_date",
            schema={"properties": {}, "required": []},
            description="Time and date",
            handler=lambda args: "12:00",
        )
    )
    return registry


def _make_executor(registry, answer_queue=None, state_machine=None):
    """Executor with stubbed feedback and publish."""
    feedback = type("F", (), {"speak": lambda self, text: None})()
    published = []

    def publish(event):
        published.append(event)

    return Executor(
        registry=registry,
        feedback=feedback,
        publish=publish,
        answer_queue=answer_queue,
        state_machine=state_machine,
    ), published


def test_executor_safe_tool_proceeds():
    """A safe tool returns 'proceed' from authorize()."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    steps = [{"tool": "open_app", "arguments": {"name": "chrome"}}]
    assert executor.authorize(steps) == "proceed"


def test_executor_blocked_tool_refused():
    """An unknown (blocked) tool returns a refusal message."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    steps = [{"tool": "delete_file", "arguments": {}}]
    assert executor.authorize(steps) == Executor.REFUSE_BLOCKED


def test_executor_confirm_tool_button_yes():
    """A confirm tool proceeds when confirmed with 'yes'."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    steps = [{"tool": "close_app", "arguments": {"name": "notepad"}}]
    # Pre-check: is_app_running must return True for confirm to proceed.
    import core.tools.executor

    core.tools.executor.is_app_running = lambda name: True
    # authorize() returns 'awaiting' — confirmation is pending
    assert executor.authorize(steps) == executor.AWAITING
    # Resolving with 'yes' proceeds and returns the tool result
    result = executor.resolve_and_proceed("yes", steps, "Closed notepad.")
    assert result == "Closed notepad"


def test_executor_confirm_tool_button_no():
    """A confirm tool is refused when confirmed with 'no'."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    steps = [{"tool": "close_app", "arguments": {"name": "notepad"}}]
    import core.tools.executor

    core.tools.executor.is_app_running = lambda name: True
    assert executor.authorize(steps) == executor.AWAITING
    result = executor.resolve_and_proceed("no", steps, "Closed notepad.")
    assert result == Executor.REFUSE_CANCELLED


def test_executor_confirm_tool_timeout_is_no():
    """A confirm tool times out and is refused."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    steps = [{"tool": "close_app", "arguments": {"name": "notepad"}}]
    import core.tools.executor

    core.tools.executor.is_app_running = lambda name: True
    assert executor.authorize(steps) == executor.AWAITING
    result = executor.resolve_and_proceed("no", steps, "Closed notepad.")
    assert result == Executor.REFUSE_CANCELLED


def test_executor_confirm_app_not_running_refuses_without_confirmation():
    """A confirm tool targeting a non-running app refuses immediately,
    without showing a confirmation popup."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    steps = [{"tool": "close_app", "arguments": {"name": "notepad"}}]
    # is_app_running returns False → app not running → refuse directly
    import core.tools.executor

    core.tools.executor.is_app_running = lambda name: False
    result = executor.authorize(steps)
    assert result == "notepad is not running."


def test_executor_plan_over_max_steps_forces_confirm():
    """A plan with more than MAX_SAFE_STEPS steps is force-confirmed."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    # 4 safe steps, but over MAX_SAFE_STEPS (3) → confirm required
    # web_search is not registered, so execution stops at that step
    steps = [
        {"tool": "open_app", "arguments": {"name": "chrome"}},
        {"tool": "web_search", "arguments": {"query": "x"}},
        {"tool": "set_volume", "arguments": {"percentage": 50}},
        {"tool": "get_time_date", "arguments": {}},
    ]
    assert executor.authorize(steps) == executor.AWAITING
    result = executor.resolve_and_proceed("yes", steps, "Done.")
    assert result == "Opened chrome; Refused: unknown tool web_search."


def test_executor_plan_over_max_steps_timeout_refused():
    """Force-confirmed plan times out → refused."""
    registry = _make_registry()
    sm = StateMachine()
    executor, _ = _make_executor(registry, state_machine=sm)
    steps = [
        {"tool": "open_app", "arguments": {"name": "chrome"}},
        {"tool": "set_volume", "arguments": {"percentage": 50}},
        {"tool": "get_time_date", "arguments": {}},
        {"tool": "web_search", "arguments": {"query": "x"}},
    ]
    assert executor.authorize(steps) == executor.AWAITING
    result = executor.resolve_and_proceed("no", steps, "Done.")
    assert result == Executor.REFUSE_CANCELLED


def test_executor_execute_steps_safe():
    """execute_steps runs a safe tool's handler and returns the result."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    steps = [{"tool": "set_volume", "arguments": {"percentage": 30}}]
    results = executor.execute_steps(steps)
    assert results == ["Volume 30%"]


def test_executor_execute_steps_unknown_tool():
    """execute_steps refuses an unknown tool."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    steps = [{"tool": "delete_everything", "arguments": {}}]
    results = executor.execute_steps(steps)
    assert results == ["Refused: unknown tool delete_everything."]


def test_executor_execute_steps_stops_on_error():
    """execute_steps stops on the first failing step."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    steps = [
        {"tool": "set_volume", "arguments": {"percentage": 30}},
        {"tool": "delete_everything", "arguments": {}},
        {"tool": "get_time_date", "arguments": {}},
    ]
    results = executor.execute_steps(steps)
    assert results == ["Volume 30%", "Refused: unknown tool delete_everything."]


def test_executor_empty_steps():
    """Empty steps proceed (just speak the LLM's reply, no action)."""
    registry = _make_registry()
    executor, _ = _make_executor(registry)
    assert executor.authorize([]) == "proceed"


# ---------------------------------------------------------------------------
# Step 12: confirmation cleanup and sanitized failures
# ---------------------------------------------------------------------------

def test_cancel_confirmation_hides_panel() -> None:
    """cancel_confirmation clears the pending confirmation and hides the HUD."""
    from core.state_machine import ConfirmClearedEvent

    registry = _make_registry()
    sm = StateMachine()
    executor, published = _make_executor(registry, state_machine=sm)

    sm.set_confirmation("Are you sure?", 10.0)
    executor.cancel_confirmation()

    assert sm.get_confirmation() is None
    assert any(isinstance(e, ConfirmClearedEvent) for e in published)


def test_ask_confirmation_drains_stale_answers() -> None:
    """A button answer from an earlier confirmation cannot answer a new one."""
    registry = _make_registry()
    answer_queue = queue.Queue()
    answer_queue.put("yes")
    sm = StateMachine()
    executor, _ = _make_executor(
        registry, answer_queue=answer_queue, state_machine=sm
    )

    steps = [{"tool": "type_text", "arguments": {"text": "hi"}}]
    assert executor.authorize(steps) == executor.AWAITING
    assert answer_queue.empty()

    executor.cancel_confirmation()


def test_execute_step_sanitizes_exception() -> None:
    """A tool exception speaks a short line; the detail stays in the log."""
    registry = _make_registry()

    def _boom(args):
        raise ValueError("super secret internal detail")

    registry.register(
        Tool(
            name="set_volume",
            schema={"properties": {"percentage": {"type": "int"}}},
            description="Set volume",
            handler=_boom,
        )
    )
    executor, _ = _make_executor(registry)

    results = executor.execute_steps(
        [{"tool": "set_volume", "arguments": {"percentage": 50}}]
    )

    assert results == ["Error: set volume failed. Check the log for details."]
    assert "secret" not in results[0]
