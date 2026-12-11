"""Yes/no answer matching and confirmation-flow helpers.

Matches spoken answers on direction (not exact words) using the yes/no
word lists from config. Provides a blocking confirmation wait that
accepts the first answer from voice or HUD buttons, with a timeout.
"""

import logging
import queue
import time

import config

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Yes / No matching
# ---------------------------------------------------------------------------

def match_answer(text: str | None) -> str | None:
    """Match a recognised answer on direction using config word lists.

    Returns "yes", "no", or None (unclear / empty).

    Matching is substring-based so "yeah, go ahead" matches yes, and
    "no, never mind" matches no. Yes takes priority if both appear.
    """
    if not text:
        return None
    lowered = text.lower()
    for word in config.YES_WORDS:
        if word in lowered:
            return "yes"
    for word in config.NO_WORDS:
        if word in lowered:
            return "no"
    return None


# ---------------------------------------------------------------------------
# Confirmation wait
# ---------------------------------------------------------------------------

class ConfirmationWait:
    """Waits for the first confirmation answer from voice or buttons.

    Parameters
    ----------
    answer_queue:
        The HUD's outgoing answer queue (yields "yes" / "no" / "cancelled").
    match_answer:
        Optional callable(text) -> "yes" | "no" | None for voice answers.
        The caller supplies the recognised text; this returns the match.
    timeout:
        Seconds to wait before treating as no (default from config).
    """

    def __init__(
        self,
        answer_queue: queue.Queue,
        match_answer=None,
        timeout: float | None = None,
    ) -> None:
        self._answer_queue = answer_queue
        self._match_answer = match_answer
        self._timeout = timeout if timeout is not None else config.CONFIRMATION_TIMEOUT

    def wait(self, voice_text: str | None = None) -> str:
        """Wait for the first answer.

        Checks a supplied voice text first (matched via match_answer), then
        polls the answer queue with short sleeps until the deadline. Returns
        "yes", "no", or "timeout".
        """
        # Voice answer supplied synchronously takes priority.
        if voice_text is not None and self._match_answer is not None:
            matched = self._match_answer(voice_text)
            if matched in ("yes", "no"):
                return matched

        deadline = time.monotonic() + self._timeout
        poll_interval = 0.1

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout"

            # Check button answer (non-blocking).
            try:
                answer = self._answer_queue.get_nowait()
            except queue.Empty:
                answer = None

            if answer == "yes":
                return "yes"
            if answer in ("no", "cancelled"):
                return "no"

            time.sleep(min(poll_interval, max(remaining, 0.0)))
