"""Stub NIM provider (NVIDIA NIM, OpenAI-compatible endpoint).

Swappable backup for Gemini via config. Same interface as GeminiProvider.
Currently a stub that returns a fallback plan without making a network
call, so the provider can be swapped in later once an endpoint and key
are configured.
"""

import logging

import config
from core.llm.base import LLMProvider, Plan
from core.llm.exceptions import InvalidResponseError, MissingKeyError
from core.secrets import get_key
from core.tools.registry import Registry

log = logging.getLogger(__name__)


class NIMProvider(LLMProvider):
    """Stub NVIDIA NIM provider.

    Same interface as GeminiProvider. Uses an OpenAI-compatible endpoint
    (base URL + API key from config/secrets). Swappable via
    ``config.LLM_PROVIDER = "nim"``.

    This stub returns a deterministic fallback plan so the rest of the
    pipeline can be wired up before a real NIM endpoint is available.
    """

    def __init__(self, registry: Registry | None = None):
        self._registry = registry

    def interpret(self, text: str) -> Plan:
        """Interpret text via NIM and return a Plan.

        Stub: returns a fallback plan with empty steps and a spoken
        message explaining NIM is not yet configured. Raises
        :class:`MissingKeyError` if no API key is stored, mirroring the
        Gemini provider's behaviour.
        """
        api_key = get_key()
        if not api_key:
            raise MissingKeyError()

        log.info("NIMProvider stub: no real endpoint configured.")
        return Plan(
            speech="NIM is not yet configured. Please use the Gemini provider.",
            steps=[],
            raw_output="",
            latency_ms=0,
        )
