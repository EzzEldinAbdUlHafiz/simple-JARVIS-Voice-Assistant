"""Answer tool: sends a simple question to the LLM and speaks back a short answer.

Never raises; on failure returns a clear spoken message.
"""

from __future__ import annotations

import json
import logging

import google.generativeai as genai

import config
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
        return "I need an API key before I can answer."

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
            return "I couldn't work that out. Try again."
        return text
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Answer tool failed")
        return f"Error: I couldn't answer that ({exc})."
