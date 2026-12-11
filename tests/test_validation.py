"""Unit tests for LLM plan validation (pure logic, no network)."""

from core.llm.base import Plan
from core.llm.validation import validate_plan
from core.tools.registry import Registry, Tool


def _make_registry() -> Registry:
    """Registry with a few tools matching the risk table schemas."""
    registry = Registry()
    registry.register(
        Tool(
            name="open_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Open an application",
            handler=lambda args: None,
        )
    )
    registry.register(
        Tool(
            name="close_app",
            schema={"properties": {"name": {"type": "str"}}, "required": ["name"]},
            description="Close an application",
            handler=lambda args: None,
        )
    )
    registry.register(
        Tool(
            name="set_volume",
            schema={"properties": {"percentage": {"type": "int"}}, "required": ["percentage"]},
            description="Set system volume",
            handler=lambda args: None,
        )
    )
    registry.register(
        Tool(
            name="get_time_date",
            schema={"properties": {}, "required": []},
            description="Get current time and date",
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
    return registry


def test_valid_plan_passes() -> None:
    """A plan using only known tools with correct argument types passes."""
    registry = _make_registry()
    plan = Plan(
        speech="Opening Chrome.",
        steps=[{"tool": "open_app", "arguments": {"name": "chrome"}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is True


def test_valid_plan_multiple_steps_passes() -> None:
    """A plan with multiple valid steps passes."""
    registry = _make_registry()
    plan = Plan(
        speech="Searching YouTube.",
        steps=[
            {"tool": "open_app", "arguments": {"name": "chrome"}},
            {"tool": "web_search", "arguments": {"query": "youtube"}},
        ],
    )
    result = validate_plan(plan, registry)
    assert result.valid is True


def test_empty_steps_passes() -> None:
    """A plan with no steps (e.g. unhandled command) passes validation."""
    registry = _make_registry()
    plan = Plan(speech="I can't help with that.", steps=[])
    result = validate_plan(plan, registry)
    assert result.valid is True


def test_unknown_tool_rejected() -> None:
    """An unknown tool name is rejected."""
    registry = _make_registry()
    plan = Plan(
        speech="Doing something.",
        steps=[{"tool": "delete_file", "arguments": {}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "unknown tool" in result.reason.lower()


def test_missing_required_argument_rejected() -> None:
    """A missing required argument is rejected."""
    registry = _make_registry()
    plan = Plan(
        speech="Opening.",
        steps=[{"tool": "open_app", "arguments": {}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "missing required argument" in result.reason.lower()


def test_wrong_argument_type_rejected() -> None:
    """A wrong argument type is rejected."""
    registry = _make_registry()
    plan = Plan(
        speech="Setting volume.",
        steps=[{"tool": "set_volume", "arguments": {"percentage": "loud"}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "expected int" in result.reason.lower()


def test_unknown_argument_rejected() -> None:
    """An argument not in the tool schema is rejected."""
    registry = _make_registry()
    plan = Plan(
        speech="Opening.",
        steps=[{"tool": "open_app", "arguments": {"name": "chrome", "extra": 1}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "unknown argument" in result.reason.lower()


def test_steps_not_a_list_rejected() -> None:
    """Non-list steps are rejected."""
    registry = _make_registry()
    plan = Plan(speech="Hi", steps="not a list")  # type: ignore[arg-type]
    result = validate_plan(plan, registry)
    assert result.valid is False


def test_step_not_an_object_rejected() -> None:
    """A step that isn't a dict is rejected."""
    registry = _make_registry()
    plan = Plan(speech="Hi", steps=["not a dict"])  # type: ignore[list-item]
    result = validate_plan(plan, registry)
    assert result.valid is False


def test_step_missing_tool_rejected() -> None:
    """A step without a 'tool' key is rejected."""
    registry = _make_registry()
    plan = Plan(speech="Hi", steps=[{"arguments": {}}])
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "missing or invalid 'tool'" in result.reason


def test_bool_is_not_int() -> None:
    """A JSON boolean is not accepted where an int is expected."""
    registry = _make_registry()
    plan = Plan(
        speech="Setting volume.",
        steps=[{"tool": "set_volume", "arguments": {"percentage": True}}],
    )
    result = validate_plan(plan, registry)
    assert result.valid is False
    assert "expected int" in result.reason.lower()
