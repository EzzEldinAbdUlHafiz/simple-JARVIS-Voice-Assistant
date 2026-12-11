"""Console demo for Step 7: LLM Layer.

Demonstrates the LLM pipeline without a real API key, using a mocked
provider. Sends "open chrome and search for youtube" and verifies a
valid, validated plan is returned. Also shows garbage output being
rejected cleanly.

Run with: python demo_llm.py
"""

import json

from core.llm.base import Plan
from core.llm.processor import LLMProcessor
from core.llm.exceptions import MissingKeyError, InvalidResponseError
from core.tools.registry import Registry, Tool


class _FakeProvider:
    """Fake provider returning canned plans for demo purposes."""

    def __init__(self, plan=None, exc=None):
        self.plan = plan
        self.exc = exc

    def interpret(self, text: str) -> Plan:
        if self.exc is not None:
            raise self.exc
        return self.plan


def _make_registry() -> Registry:
    """Build a minimal registry with the tools referenced by the demo."""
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
            name="web_search",
            schema={"properties": {"query": {"type": "str"}}, "required": ["query"]},
            description="Search the web",
            handler=lambda args: None,
        )
    )
    return registry


def demo_valid_plan() -> None:
    """Demo 1: valid plan for 'open chrome and search for youtube'."""
    registry = _make_registry()
    provider = _FakeProvider(
        plan=Plan(
            speech="Opening Chrome and searching YouTube.",
            steps=[
                {"tool": "open_app", "arguments": {"name": "chrome"}},
                {"tool": "web_search", "arguments": {"query": "youtube"}},
            ],
            raw_output=json.dumps(
                {
                    "speech": "Opening Chrome and searching YouTube.",
                    "steps": [
                        {"tool": "open_app", "arguments": {"name": "chrome"}},
                        {"tool": "web_search", "arguments": {"query": "youtube"}},
                    ],
                }
            ),
            latency_ms=1200,
        )
    )
    processor = LLMProcessor(provider=provider, registry=registry)

    text = "open chrome and search for youtube"
    line = processor.process(text)

    print("=== Demo 1: valid plan ===")
    print(f"Input:    {text!r}")
    print(f"Output:   {line!r}")
    assert line == "Opening Chrome and searching YouTube."
    print("PASS: valid, validated plan returned.\n")


def demo_rejected_plan() -> None:
    """Demo 2: garbage plan (unknown tool) is rejected cleanly."""
    registry = _make_registry()
    provider = _FakeProvider(
        plan=Plan(
            speech="Deleting everything.",
            steps=[{"tool": "delete_everything", "arguments": {}}],
            raw_output=json.dumps(
                {"speech": "Deleting everything.", "steps": [{"tool": "delete_everything", "arguments": {}}]}
            ),
            latency_ms=400,
        )
    )
    processor = LLMProcessor(provider=provider, registry=registry)

    text = "delete everything"
    line = processor.process(text)

    print("=== Demo 2: garbage plan rejected ===")
    print(f"Input:    {text!r}")
    print(f"Output:   {line!r}")
    assert line == "I couldn't work that out. Try again."
    print("PASS: unknown tool rejected, no crash.\n")


def demo_missing_key() -> None:
    """Demo 3: missing API key produces its own spoken message."""
    registry = _make_registry()
    provider = _FakeProvider(exc=MissingKeyError())
    processor = LLMProcessor(provider=provider, registry=registry)

    line = processor.process("hello")

    print("=== Demo 3: missing API key ===")
    print(f"Output:   {line!r}")
    assert line == "I need an API key before I can answer."
    print("PASS: distinct spoken message for missing key.\n")


if __name__ == "__main__":
    demo_valid_plan()
    demo_rejected_plan()
    demo_missing_key()
    print("All Step 7 demos passed.")
