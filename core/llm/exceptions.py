"""Distinct LLM failure modes.

Each exception carries a short spoken message so Jarvis can tell the user
exactly what went wrong, instead of a generic "something broke."
"""

import config


class LLMError(Exception):
    """Base class for LLM failures.

    Parameters
    ----------
    spoken_message:
        The short line Jarvis speaks for this failure.
    """

    def __init__(self, spoken_message: str):
        super().__init__(spoken_message)
        self.spoken_message = spoken_message


class MissingKeyError(LLMError):
    """No API key is stored in Windows Credential Manager."""

    def __init__(self):
        super().__init__(config.MSG_LLM_MISSING_KEY)


class BadKeyError(LLMError):
    """The API key was rejected (401/403)."""

    def __init__(self):
        super().__init__(config.MSG_LLM_BAD_KEY)


class RateLimitError(LLMError):
    """The API returned a 429 rate-limit response."""

    def __init__(self):
        super().__init__(config.MSG_LLM_RATE_LIMIT)


class TimeoutError(LLMError):
    """The LLM request exceeded the configured timeout."""

    def __init__(self):
        super().__init__(config.MSG_LLM_TIMEOUT)


class NetworkError(LLMError):
    """No network / connection error reaching the LLM service."""

    def __init__(self):
        super().__init__(config.MSG_LLM_NETWORK)


class ModelError(LLMError):
    """The requested model is not available for this API key/region."""

    def __init__(self):
        super().__init__(config.MSG_LLM_MODEL_ERROR)


class InvalidResponseError(LLMError):
    """The model output failed validation (malformed JSON, unknown tool,
    wrong argument types, etc.)."""

    def __init__(self, reason: str = "I couldn't work that out."):
        super().__init__(reason)
