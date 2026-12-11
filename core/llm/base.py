"""Base interface for LLM providers.

interpret(text) returns a Plan object with a speech string, a list of
steps (tool name and arguments), the raw model output, and the latency
in milliseconds.
"""

from dataclasses import dataclass, field


@dataclass
class Plan:
    """The structured output of an LLM interpretation.

    Parameters
    ----------
    speech:
        What Jarvis speaks back to the user (one or two sentences).
    steps:
        List of tool calls, each a dict with ``tool`` (name) and
        ``arguments`` (typed args matching the registry schema).
    raw_output:
        The raw model output string, logged for every call.
    latency_ms:
        Time spent in the LLM call, in milliseconds.
    """

    speech: str
    steps: list[dict]
    raw_output: str = ""
    latency_ms: int = 0


class LLMProvider:
    """Base class for LLM providers."""

    def interpret(self, text: str) -> Plan:
        """Interpret recognised text and return a validated Plan."""
        raise NotImplementedError("LLMProvider.interpret is not implemented yet.")
