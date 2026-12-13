"""Gemini provider implementation.

Temperature 0, 8 second timeout, one retry. Demands strict JSON output
listing every tool, its arguments, and a speech string. Every failure
mode maps to a distinct spoken message (missing key, bad key, rate
limit, timeout, no network).
"""

import json
import logging
import time

import google.generativeai as genai
from google.api_core.exceptions import (
    DeadlineExceeded,
    GoogleAPICallError,
    PermissionDenied,
    TooManyRequests,
)

import config
from core.llm.base import LLMProvider, Plan
from core.llm.exceptions import (
    BadKeyError,
    InvalidResponseError,
    LLMError,
    MissingKeyError,
    ModelError,
    NetworkError,
    RateLimitError,
    TimeoutError,
)
from core.llm.validation import validate_plan
from core.secrets import get_key
from core.tools.registry import Registry

log = logging.getLogger(__name__)

# Small pause between retries (seconds) to avoid hammering a rate-limited API.
RETRY_BACKOFF_SECONDS = 1.0


def _build_system_prompt(registry: Registry) -> str:
    """Build a system prompt that lists every registered tool with its
    typed argument schema, and demands strict JSON output only.
    """
    lines = [
        "You are JARVIS, a voice assistant for Windows.",
        "Interpret the user's spoken command and return a strict JSON plan.",
        "Return JSON only — no markdown fences, no code blocks, no prose.",
        "",
        "Available tools:",
    ]
    for name in registry.names():
        tool = registry.get(name)
        props = tool.schema.get("properties", {})
        required = tool.schema.get("required", [])
        arg_lines = []
        for arg_name, arg_schema in props.items():
            marker = " (required)" if arg_name in required else " (optional)"
            arg_lines.append(
                f"    {arg_name}: {arg_schema.get('type', 'any')}{marker}"
            )
        lines.append(f"- {name}: {tool.description}")
        lines.extend(arg_lines)
    lines.append("")
    lines.append("Output schema (JSON object, no extra keys):")
    lines.append(
        '  {"speech": "<one or two sentences>", "steps": [{"tool": "<name>", '
        '"arguments": {<arg>: <value>}}]}'
    )
    lines.append("")
    lines.append("Rules:")
    lines.append("- If the command matches no tool, return an empty steps list and a "
                 "speech explaining you cannot help with that.")
    lines.append("- Never include tools not listed above.")
    lines.append("- Never guess argument values. If a required argument is missing, "
                 "ask for it in the speech.")
    lines.append("- Keep speech to one or two sentences, suitable for speaking aloud.")
    return "\n".join(lines)


def _classify_error(exc: Exception) -> LLMError:
    """Map a raw SDK/transport exception to a distinct :class:`LLMError`."""
    # Permission denied (403) -> bad key.
    if isinstance(exc, PermissionDenied):
        return BadKeyError()
    # Too many requests (429) -> rate limit.
    if isinstance(exc, TooManyRequests):
        return RateLimitError()
    # Deadline exceeded -> timeout.
    if isinstance(exc, DeadlineExceeded):
        return TimeoutError()

    # Google API call errors: inspect the status code / message.
    if isinstance(exc, GoogleAPICallError):
        code = getattr(exc, "code", None)
        message = str(exc).lower()
        if code == 401 or "api key" in message or "authentication" in message:
            return BadKeyError()
        if code == 429 or "quota" in message or "rate limit" in message:
            return RateLimitError()
        if code == 403:
            return BadKeyError()
        if code == 404 or "model" in message and "not found" in message:
            return ModelError()
        if code == 503 or "unavailable" in message:
            return NetworkError()

    # Transport-level connection errors -> no network.
    exc_name = type(exc).__name__
    if any(token in exc_name.lower() for token in ("connection", "timeout", "socket")):
        if "timeout" in exc_name.lower():
            return TimeoutError()
        return NetworkError()

    # Fallback: unknown error treated as a network failure.
    return NetworkError()


def classify_error(exc: Exception) -> LLMError:
    """Public wrapper around :func:`_classify_error` for other tools.

    Lets the ``answer`` tool reuse the same distinct spoken messages as the
    main LLM layer instead of leaking raw exception text.
    """
    return _classify_error(exc)


def test_api_key(api_key: str, model_name: str | None = None) -> tuple[bool, str]:
    """Send one tiny request to verify an API key.

    Used by the setup wizard and the session self-check. Returns
    ``(ok, message)`` where ``message`` is spoken-ready. The key is never
    logged, printed, or included in the returned message. A single
    request is made with no retries so the check stays cheap.
    """
    if not api_key or not api_key.strip():
        return False, "No API key was entered."

    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(model_name=model_name or config.LLM_MODEL)
        response = model.generate_content(
            contents="Reply with the single word OK.",
            generation_config={"temperature": 0},
            request_options={"timeout": config.LLM_TIMEOUT},
        )
        if not response.text:
            return False, config.MSG_LLM_INVALID_RESPONSE
        return True, "API key works."
    except Exception as exc:  # noqa: BLE001 - classify every failure
        error = _classify_error(exc)
        return False, error.spoken_message


class GeminiProvider(LLMProvider):
    """Gemini free-tier provider.

    Calls the Gemini API with temperature 0, an 8 second timeout, and one
    retry. Validates that the output is strict JSON. Never guesses.
    """

    def __init__(self, registry: Registry | None = None):
        self._registry = registry
        self._model_name = config.LLM_MODEL

    def interpret(self, text: str) -> Plan:
        """Interpret text via Gemini and return a Plan.

        Retrieves the API key from Windows Credential Manager, builds a
        system prompt listing every registered tool, and calls the Gemini
        API with temperature 0 and an 8 second timeout. On any failure,
        raises a distinct :class:`LLMError` with a spoken message.
        """
        api_key = get_key()
        if not api_key:
            raise MissingKeyError()

        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name=self._model_name,
            system_instruction=_build_system_prompt(self._registry)
            if self._registry is not None
            else "",
        )

        user_prompt = (
            "Interpret this command: " + json.dumps(text, ensure_ascii=False)
        )

        last_error: LLMError | None = None
        for attempt in range(config.LLM_RETRIES + 1):
            start = time.monotonic()
            try:
                response = model.generate_content(
                    contents=user_prompt,
                    generation_config={"temperature": 0},
                    request_options={"timeout": config.LLM_TIMEOUT},
                )
                latency_ms = int((time.monotonic() - start) * 1000)
                raw_output = response.text or ""
                plan = self._parse_response(raw_output, latency_ms)
                # Validate against the registry before returning.
                if self._registry is not None:
                    result = validate_plan(plan, self._registry)
                    if not result.valid:
                        raise InvalidResponseError(result.reason)
                return plan
            except LLMError:
                # Already a distinct error; don't retry.
                raise
            except Exception as exc:  # noqa: BLE001 - classify every failure
                last_error = _classify_error(exc)
                log.warning(
                    "Gemini attempt %d failed: %s", attempt + 1, exc
                )
                if attempt < config.LLM_RETRIES:
                    time.sleep(RETRY_BACKOFF_SECONDS)
                    continue
                raise last_error

        # Should be unreachable, but satisfy type checkers.
        raise last_error or NetworkError()

    def _parse_response(self, raw_output: str, latency_ms: int) -> Plan:
        """Parse the raw model output into a :class:`Plan`.

        Strips whitespace and any accidental markdown fences, then parses
        strict JSON. On failure raises :class:`InvalidResponseError`.
        """
        text = raw_output.strip()

        # Strip accidental markdown fences if the model added them.
        if text.startswith("```"):
            text = text.strip("`")
            # Remove an optional language tag on the first line.
            newline = text.find("\n")
            if newline != -1:
                text = text[newline + 1:].strip()
            if text.endswith("```"):
                text = text[:-3].strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InvalidResponseError(
                f"I couldn't work that out. (bad JSON: {exc})"
            ) from exc

        if not isinstance(data, dict):
            raise InvalidResponseError("I couldn't work that out. (not an object)")

        speech = data.get("speech", "")
        steps = data.get("steps", [])

        if not isinstance(speech, str):
            speech = ""
        if not isinstance(steps, list):
            steps = []

        return Plan(
            speech=speech,
            steps=steps,
            raw_output=raw_output,
            latency_ms=latency_ms,
        )
