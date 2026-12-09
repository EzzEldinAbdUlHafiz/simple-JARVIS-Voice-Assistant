"""Stub NIM provider (NVIDIA NIM, OpenAI-compatible endpoint).

Swappable backup for Gemini via config. Same interface as GeminiProvider.
"""

from core.llm.base import LLMProvider, Plan


class NIMProvider(LLMProvider):
    """Stub NVIDIA NIM provider."""

    def interpret(self, text: str) -> Plan:
        """Interpret text via NIM and return a Plan."""
        raise NotImplementedError("NIMProvider.interpret is not implemented yet.")
