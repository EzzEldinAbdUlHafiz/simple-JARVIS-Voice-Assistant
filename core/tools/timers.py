"""Timer and reminder tools.

Background timers that speak and show an alert on the HUD when done.
Support several concurrent timers and cancelling. Timer state survives
while the app is running but not a restart.

Handlers are called by the executor with ``arguments: dict`` and return a
``str`` result. They never raise.

The :class:`TimerManager` is a module-level singleton. Wire it into the app
by calling ``configure(feedback=..., publish=...)`` from ``main.py`` so
timers can speak and publish HUD alerts when they fire.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class _TimerRecord:
    """A single running timer."""
    id: int
    minutes: float
    message: str
    start_time: float
    thread: threading.Thread
    cancelled: bool = field(default=False)


def _format_minutes(minutes: float) -> str:
    """Format minutes for display: whole numbers show without .0,
    sub-minute values show seconds instead."""
    if minutes <= 0:
        return "0 minutes"
    total_seconds = minutes * 60
    if total_seconds < 60:
        return f"{int(round(total_seconds))} seconds"
    if minutes == int(minutes):
        return f"{int(minutes)} minutes"
    return f"{minutes:.1f} minutes"


class TimerManager:
    """Manages background timers and reminders.

    Timers run on daemon threads. When one fires it speaks its message via
    the injected feedback engine and publishes a HUD alert via the injected
    publisher.
    """

    def __init__(self) -> None:
        self._timers: dict[int, _TimerRecord] = {}
        self._lock = threading.Lock()
        self._next_id = 1
        self._feedback = None
        self._publish = None
        self._state_machine = None

    # ------------------------------------------------------------------
    # Wiring (called once from main.py)
    # ------------------------------------------------------------------

    def configure(self, feedback=None, publish=None, state_machine=None) -> None:
        """Inject the feedback engine, event publisher and state machine.

        The state machine lets a firing timer enter SPEAKING while Jarvis is
        LISTENING, so the alert is not transcribed by the microphone.
        """
        self._feedback = feedback
        self._publish = publish
        self._state_machine = state_machine

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_timer(self, minutes: float, message: str | None = None) -> str:
        """Start a timer. Returns an id-based confirmation string."""
        if minutes is None:
            return "Refused: no timer length provided."
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            return "Refused: timer length must be a number."
        if minutes <= 0:
            return "Refused: timer length must be greater than zero."

        text = message or f"Your {_format_minutes(minutes)} timer is done."
        timer_id = self._start(minutes, text)
        return f"Timer set for {_format_minutes(minutes)} (id {timer_id})."

    def set_reminder(self, minutes: float, message: str) -> str:
        """Start a reminder with a spoken message when it fires."""
        if not message or not str(message).strip():
            return "Refused: reminder needs a message."
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            return "Refused: reminder length must be a number."
        if minutes <= 0:
            return "Refused: reminder length must be greater than zero."

        timer_id = self._start(minutes, str(message).strip())
        return f"Reminder set for {_format_minutes(minutes)} minutes: {message} (id {timer_id})."

    def cancel_timer(self, timer_id: int | None = None) -> str:
        """Cancel a specific timer by id, or all timers if id is None."""
        with self._lock:
            if timer_id is None:
                count = len(self._timers)
                for record in self._timers.values():
                    record.cancelled = True
                self._timers.clear()
                return f"Cancelled {count} timer(s)."
            record = self._timers.pop(timer_id, None)
            if record is None:
                return f"No timer with id {timer_id} is running."
            record.cancelled = True
            return f"Cancelled timer {timer_id}."

    def list_timers(self) -> list[str]:
        """Return a human-readable line for each running timer."""
        lines = []
        with self._lock:
            now = time.monotonic()
            for record in self._timers.values():
                remaining = max(0, record.start_time + record.minutes * 60 - now)
                lines.append(f"id {record.id}: {remaining:.0f}s left - {record.message}")
        return lines

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _start(self, minutes: float, message: str) -> int:
        with self._lock:
            timer_id = self._next_id
            self._next_id += 1
            record = _TimerRecord(
                id=timer_id,
                minutes=minutes,
                message=message,
                start_time=time.monotonic(),
                thread=threading.Thread(target=self._run, args=(timer_id, minutes), daemon=True),
            )
            self._timers[timer_id] = record
            record.thread.start()
        log.info("Started timer id %d for %.2f minutes: %s", timer_id, minutes, message)
        return timer_id

    def _run(self, timer_id: int, minutes: float) -> None:
        """Sleep for the duration, then fire (unless cancelled)."""
        time.sleep(minutes * 60)
        with self._lock:
            record = self._timers.pop(timer_id, None)
        if record is None or record.cancelled:
            return
        self._fire(record)

    def _fire(self, record: _TimerRecord) -> None:
        """Publish a HUD alert and speak the reminder safely.

        If Jarvis is LISTENING, the alert moves it through SPEAKING first
        so the microphone cannot transcribe its own announcement. While
        SLEEPING the mic is closed, and while PROCESSING/SPEAKING it is
        not capturing, so a plain utterance is safe there too.
        """
        text = record.message

        if self._publish is not None:
            try:
                from core.listener import MessageEvent
                self._publish(MessageEvent(text, slot="status", kind="info"))
            except Exception:  # pragma: no cover - never crash
                log.exception("Timer publish failed")

        if self._feedback is None or not getattr(self._feedback, "available", True):
            log.info("Timer fired (voice unavailable): %s", text)
            return

        if self._state_machine is not None:
            try:
                from core.state_machine import State

                state = self._state_machine.get_state()
                if state == State.LISTENING:
                    if self._state_machine.transition_if(
                        State.LISTENING, State.SPEAKING
                    ):
                        try:
                            self._feedback.speak(text)
                        except Exception:  # pragma: no cover - never crash
                            log.exception("Timer speak failed")
                            self._state_machine.transition_if(
                                State.SPEAKING, State.LISTENING
                            )
                        log.info("Timer fired: %s", text)
                        return
                elif state == State.SLEEPING:
                    try:
                        self._feedback.speak(text)
                    except Exception:  # pragma: no cover - never crash
                        log.exception("Timer speak failed")
                    log.info("Timer fired: %s", text)
                    return
                # PROCESSING / SPEAKING / ERROR: mic is not capturing.
            except Exception:  # pragma: no cover - never crash
                log.exception("Timer state check failed")

        try:
            self._feedback.speak(text)
        except Exception:  # pragma: no cover - never crash
            log.exception("Timer speak failed")
        log.info("Timer fired: %s", text)

    def shutdown(self) -> None:
        """Cancel all running timers (used on app exit). Never raises."""
        try:
            with self._lock:
                for record in self._timers.values():
                    record.cancelled = True
                self._timers.clear()
        except Exception:  # pragma: no cover - defensive
            log.exception("Timer shutdown failed")


# Module-level singleton wired from main.py.
timer_manager = TimerManager()


# ----------------------------------------------------------------------
# Tool handler entry points (called by the executor)
# ----------------------------------------------------------------------


def set_timer_handler(arguments: dict) -> str:
    """Handle ``set_timer``: {"minutes": number} or {"seconds": number}.

    Accepts either minutes or seconds. If seconds is provided, it is
    converted to minutes (e.g. 10 seconds -> 0.166 minutes).
    """
    minutes = arguments.get("minutes")
    seconds = arguments.get("seconds")

    if seconds is not None:
        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            return "Refused: timer seconds must be a number."
        if seconds <= 0:
            return "Refused: timer length must be greater than zero."
        minutes = seconds / 60.0
    elif minutes is not None:
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            return "Refused: timer minutes must be a number."
        if minutes <= 0:
            return "Refused: timer minutes must be greater than zero."
    else:
        return "Refused: no timer length provided."

    return timer_manager.set_timer(minutes)


def set_reminder_handler(arguments: dict) -> str:
    """Handle ``set_reminder``: {"minutes": int, "message": str}."""
    return timer_manager.set_reminder(
        arguments.get("minutes"), arguments.get("message", "")
    )


def cancel_timer_handler(arguments: dict) -> str:
    """Handle timer cancellation (exposed for testing/future voice use)."""
    timer_id = arguments.get("timer_id")
    return timer_manager.cancel_timer(timer_id)
