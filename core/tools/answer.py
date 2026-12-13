"""Answer tool: sends a simple question to the LLM and speaks back a short answer.

Never raises; on failure returns a clear spoken message.
"""

from __future__ import annotations

import json
import logging

import google.generativeai as genai

import config
from core.llm.gemini import classify_error
from core.secrets import get_key

log = logging.getLogger(__name__)

# Ask for one or two sentences, suitable for speaking aloud, plain text only.
_ANSWER_SYSTEM_PROMPT = (
    "You are JARVIS, a voice assistant. Answer the user's question briefly "
    "in one or two sentences, suitable for speaking aloud. Return plain text only, "
    "no markdown, no preamble."
)


def answer(arguments: dict) -> str:
    """Answer a simple question using the LLM.

    Expected arguments: {"question": "..."}.
    Returns a spoken-ready answer string, or a clear error message on failure.
    Never raises.
    """
    question = arguments.get("question", "")
    if not question or not question.strip():
        return "Refused: no question provided."

    api_key = get_key()
    if not api_key:
        return config.MSG_LLM_MISSING_KEY

    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name=config.LLM_MODEL,
            system_instruction=_ANSWER_SYSTEM_PROMPT,
        )
        response = model.generate_content(
            contents=json.dumps(question, ensure_ascii=False),
            generation_config={"temperature": 0},
            request_options={"timeout": config.LLM_TIMEOUT},
        )
        text = (response.text or "").strip()
        if not text:
            return config.MSG_LLM_INVALID_RESPONSE
        return text
    except Exception as exc:  # pragma: no cover - defensive
        # Reuse the LLM layer's classifier so a bad key, rate limit, timeout
        # or missing network gets its distinct spoken message instead of a
        # raw exception.
        log.exception("Answer tool failed")
        return classify_error(exc).spoken_message
