"""Gemini provider implementation.

Temperature 0, 8 second timeout, one retry. Demands strict JSON output
listing every tool, its arguments, and a speech string.
"""

from core.llm.base import LLMProvider, Plan


class GeminiProvider(LLMProvider):
    """Gemini free-tier provider."""

    def interpret(self, text: str) -> Plan:
        """Interpret text via Gemini and return a validated Plan."""
        raise NotImplementedError("GeminiProvider.interpret is not implemented yet.")
