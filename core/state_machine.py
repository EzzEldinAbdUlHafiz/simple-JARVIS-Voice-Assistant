"""State machine for the JARVIS assistant.

States: SLEEPING, LISTENING, PROCESSING, SPEAKING, plus an ERROR flash
that automatically returns to the previous state after about 500 ms.

Publishes every state change to a thread-safe queue for the HUD.
Registers a global hotkey that toggles SLEEPING <-> LISTENING from any
state (including PROCESSING and SPEAKING).

All state mutations are guarded by a reentrant lock so the hotkey
callback (keyboard library thread) and the listening loop (background
thread) cannot corrupt ``current`` or ``previous``.
"""

import queue
import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum, auto

import keyboard

import config

log = logging.getLogger(__name__)


class State(Enum):
    SLEEPING = auto()
    LISTENING = auto()
    PROCESSING = auto()
    SPEAKING = auto()
    ERROR = auto()


@dataclass
class StateEvent:
    """A state change event published to the HUD event queue."""

    state: State
    previous: State | None
    message: str = ""


@dataclass
class ConfirmEvent:
    """A confirmation request published to the HUD event queue.

    The HUD shows a Yes/No panel with ``question`` and ``timeout`` seconds
    before auto-treating the answer as no. Step 8 posts these when a
    confirm-tier tool needs the user's go/no-go.
    """

    question: str
    timeout: float = config.CONFIRM_DEFAULT_TIMEOUT


@dataclass
class ConfirmClearedEvent:
    """A confirmation cleared event published to the HUD event queue.

    The HUD hides the Yes/No panel when it receives this. Posted when the
    user answers, the timeout fires, the hotkey cancels it, or Jarvis goes
    back to SLEEPING.
    """


class StateMachine:
    """Tracks the current assistant state and publishes transitions.

    Parameters
    ----------
    event_queue:
        Optional thread-safe queue to publish :class:`StateEvent` objects.
        An unbounded :class:`queue.Queue` is created when not supplied.
    debounce_seconds:
        Minimum seconds between hotkey toggles (default 0.3). Prevents a
        double-press from sleeping and instantly waking Jarvis.
    """

    def __init__(
        self,
        event_queue: queue.Queue[StateEvent] | None = None,
        debounce_seconds: float = 0.3,
    ) -> None:
        self.current: State = State.SLEEPING
        self.previous: State | None = None
        self.event_queue: queue.Queue[StateEvent] = event_queue or queue.Queue()
        self._lock = threading.RLock()
        self._hotkey: str | None = None
        self._registered: bool = False
        self._error_timer: threading.Timer | None = None
        self._confirmation_timer: threading.Timer | None = None
        self._on_sleep: callable | None = None
        self._on_listening: callable | None = None
        self._on_wake: callable | None = None
        self._on_error: callable | None = None
        self._last_toggle: float = 0.0
        self._debounce = debounce_seconds
        self._wake_id: int = 0
        # Confirmation state: None when idle, otherwise a dict with
        # question, timeout, and a threading.Event to signal resolution.
        self._confirmation: dict | None = None

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    def transition(self, new_state: State, message: str = "") -> None:
        """Move to a new state, remembering the previous one, and publish.

        Cancels any pending ERROR auto-return timer.
        If entering SLEEPING, fires the ``on_sleep`` callback.
        If entering LISTENING, fires the ``on_listening`` callback and
        increments the wake id.
        """
        sleep_cb = None
        wake_cb = None
        wake_cue_cb = None
        with self._lock:
            self._cancel_error_timer_locked()
            self.previous = self.current
            self.current = new_state
            if new_state == State.SLEEPING:
                sleep_cb = self._on_sleep
                self.clear_confirmation()
            if new_state == State.LISTENING:
                self._wake_id += 1
                wake_cb = self._on_listening
                # Wake cue only on SLEEPING -> LISTENING, decided inside the lock.
                if self.previous == State.SLEEPING:
                    wake_cue_cb = self._on_wake
            event = StateEvent(new_state, self.previous, message)
            self._publish(event)
        if sleep_cb is not None:
            self._invoke(sleep_cb, "on_sleep")
        if wake_cb is not None:
            self._invoke(wake_cb, "on_listening")
        if wake_cue_cb is not None:
            self._invoke(wake_cue_cb, "on_wake")

    def get_state(self) -> State:
        """Return the current state (thread-safe)."""
        with self._lock:
            return self.current

    def get_wake_id(self) -> int:
        """Return the current wake id (increments on each SLEEPING -> LISTENING).

        The listening loop records this before capture and discards any
        result produced after the id changed, preventing stale results
        from a sleep/wake round-trip during a blocking capture.
        """
        with self._lock:
            return self._wake_id

    def transition_if(self, expected: State, new_state: State, message: str = "") -> bool:
        """Atomically transition from ``expected`` to ``new_state`` if current matches.

        Returns True if the transition happened, False otherwise. The
        compare-and-set is atomic under the lock, so the hotkey cannot
        change the state between the check and the set.
        """
        sleep_cb = None
        wake_cb = None
        wake_cue_cb = None
        with self._lock:
            if self.current != expected:
                return False
            self._cancel_error_timer_locked()
            self.previous = self.current
            self.current = new_state
            if new_state == State.SLEEPING:
                sleep_cb = self._on_sleep
            if new_state == State.LISTENING:
                self._wake_id += 1
                wake_cb = self._on_listening
                if self.previous == State.SLEEPING:
                    wake_cue_cb = self._on_wake
            event = StateEvent(new_state, self.previous, message)
            self._publish(event)
        if sleep_cb is not None:
            self._invoke(sleep_cb, "on_sleep")
        if wake_cb is not None:
            self._invoke(wake_cb, "on_listening")
        if wake_cue_cb is not None:
            self._invoke(wake_cue_cb, "on_wake")
        return True

    def error_flash(self, message: str = "Error") -> None:
        """Flash the ERROR state, then return to the previous state after ~500 ms.

        The ERROR state is published immediately. A timer automatically
        calls :meth:`return_from_error` after half a second. Any new
        transition cancels the pending timer.
        """
        with self._lock:
            self._cancel_error_timer_locked()
            self.previous = self.current
            self.current = State.ERROR
            event = StateEvent(State.ERROR, self.previous, message)
            self._error_timer = threading.Timer(config.ERROR_FLASH_SECONDS, self.return_from_error)
            self._error_timer.daemon = True
            self._error_timer.start()
        self._publish(event)
        self._invoke(self._on_error, "on_error")

    def return_from_error(self) -> None:
        """Return to the state that was active before the error flash.

        Safe to call from the auto-return timer thread. No-op if not
        currently in ERROR.
        """
        with self._lock:
            if self.current != State.ERROR:
                return
            self._cancel_error_timer_locked()
            previous = self.previous or State.SLEEPING
            self.previous = State.ERROR
            self.current = previous
            event = StateEvent(previous, State.ERROR, "Resumed after error")
        self._publish(event)

    def _cancel_error_timer_locked(self) -> None:
        """Caller must hold ``_lock``."""
        if self._error_timer is not None:
            self._error_timer.cancel()
            self._error_timer = None

    def _invoke(self, callback, label: str) -> None:
        """Run a transition callback; log and swallow its exception.

        A broken cue/cancel callback must never break the hotkey or leave
        the state machine half-updated.
        """
        if callback is None:
            return
        try:
            callback()
        except Exception:  # pragma: no cover - defensive
            log.exception("State callback %r failed", label)

    # ------------------------------------------------------------------
    # Confirmation state (async voice + button confirmation)
    # ------------------------------------------------------------------

    def set_confirmation(self, question: str, timeout: float) -> threading.Event:
        """Set a pending confirmation and return an event that is set when
        the confirmation is resolved (answered yes/no, timed out, or
        cancelled).

        Only one confirmation can be pending at a time. Calling this while
        one is already pending replaces it.
        """
        resolve_event = threading.Event()
        with self._lock:
            self._cancel_confirmation_timer_locked()
            self._confirmation = {
                "question": question,
                "timeout": timeout,
                "resolve_event": resolve_event,
                "answer": None,
            }
            self._confirmation_timer = threading.Timer(timeout, self._resolve_confirmation_locked, args=("no",))
            self._confirmation_timer.daemon = True
            self._confirmation_timer.start()
        return resolve_event

    def resolve_confirmation(self, answer: str) -> bool:
        """Resolve a pending confirmation with ``"yes"`` or ``"no"``.

        Returns True if a confirmation was pending and was resolved,
        False if no confirmation was pending.
        """
        with self._lock:
            if self._confirmation is None:
                return False
            return self._resolve_confirmation_locked(answer)

    def _resolve_confirmation_locked(self, answer: str) -> bool:
        """Caller must hold ``_lock``."""
        if self._confirmation is None:
            return False
        self._confirmation["answer"] = answer
        self._confirmation["resolve_event"].set()
        self._cancel_confirmation_timer_locked()
        self._confirmation = None
        return True

    def clear_confirmation(self) -> None:
        """Clear any pending confirmation without resolving it (e.g. when
        going to SLEEPING or on hotkey cancel)."""
        with self._lock:
            self._cancel_confirmation_timer_locked()
            self._confirmation = None

    def get_confirmation(self) -> dict | None:
        """Return the pending confirmation dict, or None if idle."""
        with self._lock:
            if self._confirmation is None:
                return None
            return {
                "question": self._confirmation["question"],
                "timeout": self._confirmation["timeout"],
                "resolve_event": self._confirmation["resolve_event"],
                "answer": self._confirmation["answer"],
            }

    def _cancel_confirmation_timer_locked(self) -> None:
        """Caller must hold ``_lock``."""
        if self._confirmation_timer is not None:
            self._confirmation_timer.cancel()
            self._confirmation_timer = None

    # ------------------------------------------------------------------
    # Hotkey (wake / sleep toggle)
    # ------------------------------------------------------------------

    def toggle_wake(self) -> None:
        """Toggle between SLEEPING and LISTENING.

        Intended as the callback for the global hotkey. Works from any
        state, including PROCESSING and SPEAKING. Debounced at
        ``_debounce_seconds`` to ignore double-presses.
        """
        now = time.monotonic()
        if now - self._last_toggle < self._debounce:
            return
        self._last_toggle = now
        sleep_cb = None
        wake_cb = None
        with self._lock:
            if self.current == State.SLEEPING:
                new_state = State.LISTENING
                message = "Wake up"
            else:
                new_state = State.SLEEPING
                message = "Sleep"
            sleep_cb, wake_cb, wake_cue_cb = self._do_transition_locked(new_state, message)
        # Call callbacks outside the lock so they can't deadlock
        # if they re-enter this state machine.
        if sleep_cb is not None:
            self._invoke(sleep_cb, "on_sleep")
        if wake_cb is not None:
            self._invoke(wake_cb, "on_listening")
        if wake_cue_cb is not None:
            self._invoke(wake_cue_cb, "on_wake")

    def _do_transition_locked(self, new_state: State, message: str) -> None:
        """Caller must hold ``_lock``. Returns the sleep callback (if any)
        to be invoked outside the lock by the caller."""
        self._cancel_error_timer_locked()
        self.previous = self.current
        self.current = new_state
        sleep_cb = None
        wake_cb = None
        wake_cue_cb = None
        if new_state == State.SLEEPING:
            sleep_cb = self._on_sleep
            self.clear_confirmation()
        if new_state == State.LISTENING:
            self._wake_id += 1
            wake_cb = self._on_listening
            if self.previous == State.SLEEPING:
                wake_cue_cb = self._on_wake
        event = StateEvent(new_state, self.previous, message)
        self._publish(event)
        return sleep_cb, wake_cb, wake_cue_cb

    def register_hotkey(self, hotkey: str = "ctrl+alt+j") -> None:
        """Register the global hotkey for wake/sleep toggle.

        Pressing the hotkey toggles SLEEPING <-> LISTENING from any state.

        Raises
        ------
        RuntimeError
            If the hotkey cannot be registered. The most common cause on
            Windows is a conflict with another application's hotkey; try
            choosing a different hotkey in config.py.
        """
        if self._registered:
            return
        try:
            keyboard.add_hotkey(hotkey, self.toggle_wake)
            self._hotkey = hotkey
            self._registered = True
        except Exception as exc:
            raise RuntimeError(
                f"Failed to register global hotkey '{hotkey}': {exc}. "
                "The most common cause is a conflict with another "
                "application's hotkey. Try choosing a different hotkey "
                "in config.py."
            ) from exc

    def unregister_hotkey(self) -> None:
        """Unregister the global hotkey and cancel any pending error timer."""
        with self._lock:
            self._cancel_error_timer_locked()
        if self._registered and self._hotkey is not None:
            try:
                keyboard.remove_hotkey(self._hotkey)
            except Exception:
                pass
            self._registered = False
            self._hotkey = None

    def is_hotkey_registered(self) -> bool:
        """Return True if a global hotkey is currently registered."""
        with self._lock:
            return self._registered

    def reregister_hotkey(self, new_hotkey: str) -> None:
        """Replace the registered global hotkey with ``new_hotkey``.

        Removes the current hotkey (if any), registers the new one, and
        on failure rolls back so the old hotkey keeps working. Raises the
        same clear :class:`RuntimeError` as :meth:`register_hotkey` when
        the new hotkey cannot be registered (most commonly a conflict
        with another application's hotkey).
        """
        with self._lock:
            old_hotkey = self._hotkey
            was_registered = self._registered

        if was_registered and old_hotkey is not None:
            try:
                keyboard.remove_hotkey(old_hotkey)
            except Exception:
                pass

        try:
            keyboard.add_hotkey(new_hotkey, self.toggle_wake)
        except Exception as exc:
            # Roll back so the old hotkey keeps working.
            if was_registered and old_hotkey is not None:
                try:
                    keyboard.add_hotkey(old_hotkey, self.toggle_wake)
                except Exception:
                    pass
            raise RuntimeError(
                f"Failed to register global hotkey '{new_hotkey}': {exc}. "
                "The most common cause is a conflict with another "
                "application's hotkey. Try choosing a different hotkey."
            ) from exc

        with self._lock:
            self._hotkey = new_hotkey
            self._registered = True

    def set_on_sleep(self, callback) -> None:
        """Set a callback fired whenever the state transitions to SLEEPING.

        Intended for Step 12: cancel any in-flight speech, pending
        confirmation, or timers when the user puts Jarvis to sleep.
        """
        with self._lock:
            self._on_sleep = callback

    def set_on_listening(self, callback) -> None:
        """Set a callback fired whenever the state transitions to LISTENING.

        The listening loop uses this to unblock its wake event when the
        hotkey wakes Jarvis from SLEEPING.
        """
        with self._lock:
            self._on_listening = callback

    def set_on_wake(self, callback) -> None:
        """Set a callback fired only on SLEEPING -> LISTENING.

        The decision is made inside the lock from the old state, and the
        hook is invoked after the lock is released so it can safely
        re-enter the state machine. Intended for playing the wake cue
        without chiming on every return to LISTENING.
        """
        with self._lock:
            self._on_wake = callback

    def set_on_error(self, callback) -> None:
        """Set a callback fired whenever the state transitions to ERROR.

        Intended for playing the error cue. Invoked after the lock is
        released so it can safely re-enter the state machine.
        """
        with self._lock:
            self._on_error = callback

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _publish(self, event: StateEvent) -> None:
        """Publish a state change to the event queue (non-blocking)."""
        self.event_queue.put(event)
