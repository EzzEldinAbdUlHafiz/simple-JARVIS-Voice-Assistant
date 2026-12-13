"""Voice note tool: record until a pause or the word "stop", save to notes folder.

Never raises; returns a spoken confirmation.
"""

from __future__ import annotations

import datetime
import logging
import re
from pathlib import Path

import config
from core.listener import MicrophoneSource, ResultKind
from core.recognizer import GoogleRecognizer

log = logging.getLogger(__name__)

# Folder for saved notes: a "voice notes" folder in the project directory.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
NOTES_DIR = PROJECT_ROOT / "voice notes"


def voice_note(arguments: dict) -> str:
    """Record a voice note and save it as a timestamped text file.

    Expected arguments: {"content": "<optional text>"}.
    When ``content`` is provided, it is saved directly (useful when the LLM
    supplies it). Otherwise the tool records from the microphone until a
    pause or the word "stop", transcribes what was said, and saves it to a
    timestamped file under the project "voice notes" folder.

    Returns a spoken-ready confirmation string. Never raises.
    """
    content = arguments.get("content", "")

    # If content was supplied (e.g. by the LLM), save it directly.
    if content and content.strip():
        return _save_note(content.strip())

    # Otherwise record from the microphone.
    try:
        recognizer = GoogleRecognizer()
        mic = MicrophoneSource(recognizer)
        result = mic.get_command()
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to set up voice note recording")
        return f"Error: I couldn't record your note ({exc})."

    if result.kind != ResultKind.SPEECH or not result.text:
        if result.kind == ResultKind.SILENCE:
            return "I didn't hear anything. Your note was not saved."
        if result.kind == ResultKind.UNINTELLIGIBLE:
            return "I couldn't make that out. Your note was not saved."
        return f"Error: {result.error_detail or 'recording failed'}."

    text = result.text.strip()
    # Trim at the word "stop" if present (standalone or mid-sentence).
    lowered = text.lower()
    stop_match = re.search(r"\bstop\b", lowered)
    if stop_match:
        text = text[: stop_match.start()].strip()
    if not text:
        return "Your note was empty. Nothing was saved."

    return _save_note(text)


def _save_note(text: str) -> str:
    """Save text to a timestamped note file. Returns a spoken confirmation."""
    try:
        NOTES_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_text = "".join(c for c in text if c.isalnum() or c in " _-").strip()
        short = safe_text[:40] or "note"
        filename = f"{timestamp}_{short}.txt"
        path = NOTES_DIR / filename
        path.write_text(text, encoding="utf-8")
        log.info("Saved voice note: %s", path)
        return "Saved your voice note."
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Failed to save voice note")
        return f"Error: I couldn't save your note ({exc})."
