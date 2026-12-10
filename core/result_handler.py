"""core/result_handler.py — maps recognition results to spoken lines + HUD messages.

Takes a :class:`CommandResult` and decides:

* what line to speak (returned to the caller, which performs the state-machine
  CAS before calling :meth:`core.feedback.Feedback.speak`), and
* what HUD :class:`core.listener.MessageEvent` to publish (status kinds only;
  SPEECH is already on the queue as a :class:`RecognitionEvent`).

Spoken lines are rate-limited with per-kind cooldowns; HUD messages are always
published. A clock callable is injected (default ``time.monotonic``) so tests
can fast-forward time without sleeping.

This module does not import the state machine or feedback; the caller wires
the returned line to :meth:`StateMachine.transition_if` and
:meth:`Feedback.speak`. The cooldown is only consumed (via :meth:`commit`)
after the CAS succeeds, so a failed hotkey interrupt does not "spend" a line.
"""

import logging
import threading
import time

from core.listener import CommandResult, MessageEvent, ResultKind
import config

log = logging.getLogger(__name__)


class ResultHandler:
    """Maps a :class:`CommandResult` to a speakable line and a HUD message.

    Parameters
    ----------
    publish:
        Callable accepting a :class:`MessageEvent` (enqueued to the HUD).
    clock:
        Optional callable returning the current monotonic time (default
        ``time.monotonic``). Inject a fake for deterministic cooldown tests.
    demo_mode:
        When True, SPEECH results return "You said: <text>" for speaking
        (demo/self-hearing testing only). Production code should leave this
        False so recognized text is not spoken back.
    """

    def __init__(self, publish, clock=None, demo_mode=False):
        self._publish = publish
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._demo_mode = demo_mode
        # Last time each spoken line kind was committed as spoken.
        # Start at -inf so the first utterance is always allowed.
        self._last_spoken = {
            ResultKind.UNINTELLIGIBLE: float("-inf"),
            ResultKind.SERVICE_FAILURE: float("-inf"),
            ResultKind.MIC_ERROR: float("-inf"),
        }

    # ------------------------------------------------------------------
    # Cooldown helpers
    # ------------------------------------------------------------------

    def _cooldown_for(self, kind):
        if kind == ResultKind.UNINTELLIGIBLE:
            return config.UNCLEAR_COOLDOWN
        if kind == ResultKind.SERVICE_FAILURE:
            return config.SERVICE_FAILURE_COOLDOWN
        if kind == ResultKind.MIC_ERROR:
            return config.MIC_ERROR_COOLDOWN
        return 0.0

    def _spoken_line_for(self, kind):
        if kind == ResultKind.UNINTELLIGIBLE:
            return config.MSG_UNINTELLIGIBLE
        if kind == ResultKind.SERVICE_FAILURE:
            return config.MSG_SERVICE_FAILURE
        if kind == ResultKind.MIC_ERROR:
            return config.MSG_MIC_ERROR
        return None

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def handle(self, result):
        """Handle a :class:`CommandResult`.

        Always publishes a HUD status message event for UNINTELLIGIBLE,
        SERVICE_FAILURE and MIC_ERROR (never for SILENCE or SPEECH).

        Returns the line to speak (subject to cooldown) or ``None`` if nothing
        should be spoken. The cooldown is NOT consumed here; call
        :meth:`commit` after the state-machine CAS succeeds. Never raises.
        """
        try:
            return self._handle(result)
        except Exception:  # pragma: no cover - defensive, never crash
            log.warning("ResultHandler.handle raised", exc_info=True)
            return None

    def _handle(self, result):
        kind = result.kind

        if kind == ResultKind.SILENCE:
            # Do nothing: no speech, no cue, no HUD message.
            return None

        if kind == ResultKind.SPEECH:
            # RecognitionEvent already carries the text to the HUD; do not
            # publish a duplicate message. In production, do not speak it
            # back (Step 6+ owns the reply). In demo mode, repeat it for
            # self-hearing / SPEAKING->LISTENING testing.
            if self._demo_mode:
                return f"You said: {result.text}"
            return None

        # Status kinds: UNINTELLIGIBLE, SERVICE_FAILURE, MIC_ERROR.
        # Always publish the HUD status message.
        line = self._spoken_line_for(kind)
        detail = result.error_detail or ""
        message_text = line if line else detail
        self._publish(
            MessageEvent(text=message_text, slot="status", kind="error")
        )

        # Return the line to speak (subject to cooldown) or None if
        # suppressed. Cooldown not yet consumed.
        return self._line_if_cooldown_allows(kind, line)

    def _line_if_cooldown_allows(self, kind, line):
        """Return ``line`` if cooldown allows, else None. Does not consume."""
        now = self._clock()
        with self._lock:
            last = self._last_spoken.get(kind, 0.0)
            if now - last < self._cooldown_for(kind):
                # Suppressed: do not speak, do not enter SPEAKING.
                return None
        return line

    def commit(self, kind):
        """Record that a line of ``kind`` was spoken, consuming its cooldown.

        Call this only after the state-machine CAS succeeded and the line was
        handed to Feedback.speak. Never blocks.
        """
        with self._lock:
            self._last_spoken[kind] = self._clock()
