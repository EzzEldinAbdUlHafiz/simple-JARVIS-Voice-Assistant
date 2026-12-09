"""Base interface for LLM providers.

interpret(text) returns a Plan object with a speech string and a list of
steps (tool name and arguments).
"""

from dataclasses import dataclass


@dataclass
class Plan:
    """The structured output of an LLM interpretation."""

    speech: str
    steps: list[dict]


class LLMProvider:
    """Base class for LLM providers."""

    def interpret(self, text: str) -> Plan:
        """Interpret recognised text and return a Plan."""
        raise NotImplementedError("LLMProvider.interpret is not implemented yet.")
