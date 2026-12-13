"""core/crash.py — last-resort reporting for unexpected exceptions.

When something slips past the normal error handling (a bug in a thread, a
Tk callback, or the main thread), the user must still see and hear that
Jarvis is alive. :class:`CrashReporter` logs the traceback, publishes an
error line to the HUD, flashes the ERROR state and speaks a short line
(throttled so repeated failures do not spam the speaker).

The reporter never raises: every hook is wrapped so a failure inside the
reporting path cannot take the app down or recurse.
"""

import logging
import sys
import threading
import time

import config

log = logging.getLogger(__name__)


class CrashReporter:
    """Report unhandled exceptions without crashing the app.

    Parameters
    ----------
    publish:
        Callable that accepts a :class:`core.listener.MessageEvent`. When
        None, the HUD is not updated.
    feedback:
        Speech sink (``Feedback`` or a fake). When None or unavailable,
        nothing is spoken.
    state_machine:
        Optional :class:`core.state_machine.StateMachine`; when present,
        ``error_flash`` is triggered for the red ERROR state.
    logger:
        Standard library logger. Defaults to this module's logger.
    speak_cooldown:
        Minimum seconds between spoken crash notices.
    """

    def __init__(
        self,
        publish=None,
        feedback=None,
        state_machine=None,
        logger=None,
        speak_cooldown=None,
    ) -> None:
        self._publish = publish
        self._feedback = feedback
        self._state_machine = state_machine
        self._log = logger or log
        self._speak_cooldown = (
            config.CRASH_SPEAK_COOLDOWN
            if speak_cooldown is None
            else float(speak_cooldown)
        )
        self._last_spoken = float("-inf")
        # Non-blocking guard: if reporting itself fails or two threads report
        # at once, the second report is dropped rather than recursing.
        self._guard = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def report(self, exc: BaseException, where: str = "background") -> None:
        """Log, publish, flash and (throttled) speak an unexpected exception."""
        if not self._guard.acquire(blocking=False):
            return
        try:
            self._log_exception(exc, where)
            self._publish_error()
            self._flash_error()
            self._speak_error()
        finally:
            self._guard.release()

    def install(self, root=None) -> None:
        """Install sys, threading and (when given) Tk exception hooks."""
        try:
            sys.excepthook = self._sys_hook
        except Exception:
            pass
        try:
            threading.excepthook = self._thread_hook
        except Exception:
            pass
        if root is not None:
            try:
                root.report_callback_exception = self._tk_hook
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Internals — each step is isolated and never raises
    # ------------------------------------------------------------------

    def _log_exception(self, exc: BaseException, where: str) -> None:
        try:
            self._log.error(
                "Unhandled exception (%s): %s",
                where,
                exc,
                exc_info=(type(exc), exc, exc.__traceback__),
            )
        except Exception:
            pass

    def _publish_error(self) -> None:
        if self._publish is None:
            return
        try:
            # Imported lazily to keep this module free of audio/Tk imports.
            from core.listener import MessageEvent

            self._publish(
                MessageEvent(
                    text=config.MSG_INTERNAL_ERROR,
                    slot="status",
                    kind="error",
                )
            )
        except Exception:
            pass

    def _flash_error(self) -> None:
        if self._state_machine is None:
            return
        try:
            self._state_machine.error_flash("Internal error")
        except Exception:
            pass

    def _speak_error(self) -> None:
        if self._feedback is None:
            return
        now = time.monotonic()
        if now - self._last_spoken < self._speak_cooldown:
            return
        self._last_spoken = now
        try:
            if getattr(self._feedback, "available", True):
                self._feedback.speak(config.MSG_INTERNAL_ERROR)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Hook adapters
    # ------------------------------------------------------------------

    def _sys_hook(self, exc_type, exc_value, exc_tb) -> None:
        try:
            self.report(exc_value, "main thread")
        except Exception:
            pass

    def _thread_hook(self, args) -> None:
        thread = getattr(args, "thread", None)
        name = getattr(thread, "name", "background")
        try:
            self.report(args.exc_value, f"thread {name}")
        except Exception:
            pass

    def _tk_hook(self, exc_type, exc_value, exc_tb) -> None:
        try:
            self.report(exc_value, "Tk callback")
        except Exception:
            pass
