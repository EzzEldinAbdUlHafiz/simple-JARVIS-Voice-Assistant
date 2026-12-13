"""Strict plan validation against the tool registry.

The LLM never decides risk; this module validates that a plan only uses
registered tools with correctly typed arguments. Any rejection counts as
a failed command — Jarvis never guesses.
"""

from core.llm.base import Plan
from core.tools.registry import Registry


class ValidationResult:
    """Outcome of validating a plan.

    Parameters
    ----------
    valid:
        True if every step uses a known tool with valid argument types.
    reason:
        Human-readable explanation when ``valid`` is False.
    """

    def __init__(self, valid: bool, reason: str = ""):
        self.valid = valid
        self.reason = reason


def _is_type(value, expected_type: str) -> bool:
    """Check whether a JSON-decoded value matches an expected type name.

    Supported type names: "str", "int", "float", "bool", "list", "dict",
    and "any".  ``None`` matches nothing (a missing argument is invalid
    unless the schema marks it optional — this implementation treats all
    schema arguments as required).
    """
    if expected_type == "any":
        return True
    if expected_type == "str":
        return isinstance(value, str)
    if expected_type == "int":
        # bool is a subclass of int in Python; exclude it explicitly.
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "bool":
        return isinstance(value, bool)
    if expected_type == "list":
        return isinstance(value, list)
    if expected_type == "dict":
        return isinstance(value, dict)
    return False


def _validate_arguments(arguments: dict, schema: dict) -> str | None:
    """Validate a single step's arguments against a tool schema.

    Returns an error message string, or None if valid.
    """
    if not isinstance(arguments, dict):
        return "arguments must be an object"

    properties = schema.get("properties", {})
    required = schema.get("required", [])

    # Every required argument must be present.
    for name in required:
        if name not in arguments:
            return f"missing required argument: {name}"

    # Every provided argument must be in the schema and match its type.
    for name, value in arguments.items():
        if name not in properties:
            return f"unknown argument: {name}"
        expected_type = properties[name].get("type", "any")
        if not _is_type(value, expected_type):
            return (
                f"argument {name!r} expected {expected_type}, "
                f"got {type(value).__name__}"
            )

    return None


def validate_plan(plan: Plan, registry: Registry) -> ValidationResult:
    """Validate a Plan against the tool registry.

    Checks:
    * Every step's tool name exists in the registry.
    * Every step's arguments match the tool's typed schema.
    * No unknown tools, no wrong types, no missing required arguments.

    Returns a :class:`ValidationResult`. On failure, ``reason`` explains
    why and the caller should treat it as a failed command.
    """
    if not isinstance(plan.steps, list):
        return ValidationResult(False, "steps must be a list")

    for i, step in enumerate(plan.steps):
        if not isinstance(step, dict):
            return ValidationResult(False, f"step {i} must be an object")

        tool_name = step.get("tool")
        if not isinstance(tool_name, str):
            return ValidationResult(False, f"step {i}: missing or invalid 'tool'")

        tool = registry.get(tool_name)
        if tool is None:
            return ValidationResult(False, f"unknown tool: {tool_name}")

        arguments = step.get("arguments", {})
        error = _validate_arguments(arguments, tool.schema)
        if error is not None:
            return ValidationResult(False, f"step {i} ({tool_name}): {error}")

    return ValidationResult(True)
