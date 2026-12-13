"""Unit tests for the state machine (pure logic)."""

import queue
import threading
import time
from unittest.mock import patch

import pytest

from core.state_machine import State, StateEvent, StateMachine


def test_initial_state_is_sleeping() -> None:
    """A fresh state machine starts in SLEEPING with no previous state."""
    sm = StateMachine(debounce_seconds=0)
    assert sm.current == State.SLEEPING
    assert sm.previous is None


def test_transition_remembers_previous_and_publishes() -> None:
    """transition() updates state, remembers previous, and publishes an event."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "Hotkey pressed")

    assert sm.current == State.LISTENING
    assert sm.previous == State.SLEEPING

    event = sm.event_queue.get_nowait()
    assert isinstance(event, StateEvent)
    assert event.state == State.LISTENING
    assert event.previous == State.SLEEPING
    assert event.message == "Hotkey pressed"


def test_error_flash_sets_error_and_keeps_previous() -> None:
    """error_flash() moves to ERROR while remembering the prior state."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "Wake")
    sm.error_flash("Mic unplugged")

    assert sm.current == State.ERROR
    assert sm.previous == State.LISTENING

    # Drain all events; the last one must be the ERROR flash.
    events = []
    while not sm.event_queue.empty():
        events.append(sm.event_queue.get_nowait())
    assert events[-1].state == State.ERROR
    assert events[-1].message == "Mic unplugged"


def test_error_flash_auto_returns_after_timer() -> None:
    """error_flash() returns to the previous state automatically after ~500 ms."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "Thinking")
    sm.error_flash("Recognition failed")

    assert sm.current == State.ERROR
    time.sleep(0.7)  # Wait longer than the 0.5 s flash timer

    assert sm.current == State.PROCESSING

    # The resumed event should be in the queue.
    events = []
    while not sm.event_queue.empty():
        events.append(sm.event_queue.get_nowait())
    assert any(e.state == State.PROCESSING for e in events)


def test_return_from_error_restores_previous() -> None:
    """return_from_error() goes back to the state before the error flash."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "Recognised speech")
    sm.error_flash("Recognition failed")
    sm.return_from_error()

    assert sm.current == State.PROCESSING
    assert sm.previous == State.ERROR


def test_return_from_error_is_noop_when_not_in_error() -> None:
    """return_from_error() does nothing when not in ERROR state."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "Wake")
    sm.return_from_error()
    assert sm.current == State.LISTENING


def test_toggle_wake_from_sleeping_goes_to_listening() -> None:
    """toggle_wake() from SLEEPING moves to LISTENING."""
    sm = StateMachine(debounce_seconds=0)
    sm.toggle_wake()
    assert sm.current == State.LISTENING
    assert sm.previous == State.SLEEPING


def test_toggle_wake_from_listening_goes_to_sleeping() -> None:
    """toggle_wake() from LISTENING moves to SLEEPING."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "Wake")
    sm.toggle_wake()
    assert sm.current == State.SLEEPING
    assert sm.previous == State.LISTENING


def test_toggle_wake_from_processing_goes_to_sleeping() -> None:
    """toggle_wake() from PROCESSING moves to SLEEPING (hotkey works mid-process)."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "Thinking")
    sm.toggle_wake()
    assert sm.current == State.SLEEPING
    assert sm.previous == State.PROCESSING


def test_toggle_wake_from_speaking_goes_to_sleeping() -> None:
    """toggle_wake() from SPEAKING moves to SLEEPING (hotkey interrupts speech)."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.SPEAKING, "Speaking reply")
    sm.toggle_wake()
    assert sm.current == State.SLEEPING
    assert sm.previous == State.SPEAKING


def test_toggle_wake_from_error_goes_to_sleeping() -> None:
    """toggle_wake() from ERROR moves to SLEEPING."""
    sm = StateMachine(debounce_seconds=0)
    sm.error_flash("Something broke")
    sm.toggle_wake()
    assert sm.current == State.SLEEPING


def test_debounce_ignores_rapid_toggles() -> None:
    """toggle_wake() ignores a second press within the debounce window."""
    sm = StateMachine(debounce_seconds=1.0)
    sm.toggle_wake()
    assert sm.current == State.LISTENING

    # Immediate second press should be ignored by debounce.
    sm.toggle_wake()
    assert sm.current == State.LISTENING

    # After the debounce window, it works again.
    time.sleep(1.1)
    sm.toggle_wake()
    assert sm.current == State.SLEEPING


def test_debounce_default_is_300ms() -> None:
    """The default debounce is 0.3 seconds."""
    sm = StateMachine()
    assert sm._debounce == 0.3


def test_event_queue_is_thread_safe() -> None:
    """The event queue can be written to from multiple threads without error."""
    sm = StateMachine(debounce_seconds=0)
    errors: list[Exception] = []

    def publish_many() -> None:
        try:
            for i in range(50):
                sm.transition(State.LISTENING, f"msg {i}")
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(exc)

    threads = [threading.Thread(target=publish_many) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert sm.event_queue.qsize() == 250


def test_state_consistency_under_concurrent_access() -> None:
    """current and previous remain consistent under concurrent transitions."""
    sm = StateMachine(debounce_seconds=0)
    seen_states: list[State] = []
    lock = threading.Lock()

    def reader() -> None:
        for _ in range(100):
            with sm._lock:
                seen_states.append(sm.current)
            time.sleep(0.001)

    def writer() -> None:
        for _ in range(50):
            sm.transition(State.LISTENING, "r")
            sm.transition(State.SLEEPING, "s")

    threads = [threading.Thread(target=reader), threading.Thread(target=writer)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Every observed state must be a valid State enum value.
    assert all(isinstance(s, State) for s in seen_states)


def test_on_sleep_callback_fires() -> None:
    """set_on_sleep() callback fires when transitioning to SLEEPING."""
    sm = StateMachine(debounce_seconds=0)
    calls: list[str] = []
    sm.set_on_sleep(lambda: calls.append("sleeping"))

    sm.transition(State.LISTENING, "wake")
    assert calls == []
    sm.toggle_wake()  # LISTENING -> SLEEPING
    assert calls == ["sleeping"]


def test_on_sleep_callback_not_fired_on_other_states() -> None:
    """set_on_sleep() callback does not fire for non-SLEEPING transitions."""
    sm = StateMachine(debounce_seconds=0)
    calls: list[str] = []
    sm.set_on_sleep(lambda: calls.append("sleeping"))

    sm.transition(State.PROCESSING, "thinking")
    assert calls == []


def test_register_hotkey_success(monkeypatch) -> None:
    """register_hotkey() marks itself registered when keyboard.add_hotkey works."""
    with patch("keyboard.add_hotkey") as mock_add:
        sm = StateMachine()
        sm.register_hotkey("ctrl+alt+j")
        assert sm._registered is True
        assert sm._hotkey == "ctrl+alt+j"
        mock_add.assert_called_once_with("ctrl+alt+j", sm.toggle_wake)


def test_register_hotkey_failure_raises_clear_error(monkeypatch) -> None:
    """register_hotkey() raises RuntimeError on failure, mentioning conflicts."""
    with patch("keyboard.add_hotkey", side_effect=OSError("access denied")):
        sm = StateMachine()
        try:
            sm.register_hotkey("ctrl+alt+j")
        except RuntimeError as exc:
            msg = str(exc)
            assert "Failed to register global hotkey" in msg
            assert "conflict" in msg.lower()
        else:  # pragma: no cover - we expect an exception
            raise AssertionError("Expected RuntimeError")


def test_unregister_hotkey(monkeypatch) -> None:
    """unregister_hotkey() calls keyboard.remove_hotkey and clears state."""
    with patch("keyboard.add_hotkey"), patch("keyboard.remove_hotkey") as mock_remove:
        sm = StateMachine()
        sm.register_hotkey("ctrl+alt+j")
        sm.unregister_hotkey()
        assert sm._registered is False
        assert sm._hotkey is None
        mock_remove.assert_called_once_with("ctrl+alt+j")


def test_error_flash_does_not_override_sleep() -> None:
    """If hotkey puts Jarvis to sleep during the 500 ms flash, the timer
    must not force a return to the previous state."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "Thinking")
    sm.error_flash("Recognition failed")
    assert sm.current == State.ERROR

    # Put Jarvis to sleep while the flash timer is still pending.
    sm.toggle_wake()
    assert sm.current == State.SLEEPING

    # Wait longer than the 0.5 s flash timer.
    time.sleep(0.7)

    # State must still be SLEEPING — timer should have bailed out.
    assert sm.current == State.SLEEPING


def test_unregister_cancels_error_timer() -> None:
    """unregister_hotkey() cancels any pending error-flash timer."""
    sm = StateMachine(debounce_seconds=0)
    sm.error_flash("Boom")
    assert sm._error_timer is not None
    sm.unregister_hotkey()
    assert sm._error_timer is None


def test_on_sleep_callback_can_reenter_without_deadlock() -> None:
    """The on_sleep callback fires outside the lock, so it can safely
    re-enter the state machine (e.g. Step 12 cancelling speech)."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "Wake")  # get out of initial SLEEPING
    reentered = False

    def sleep_cb() -> None:
        nonlocal reentered
        # Simulate Step 12 cancelling speech, which transitions states.
        sm.transition(State.PROCESSING, "callback re-entry")
        reentered = True

    sm.set_on_sleep(sleep_cb)
    sm.toggle_wake()  # LISTENING -> SLEEPING, triggers sleep_cb

    assert reentered
    # Callback re-entered and set PROCESSING, overriding SLEEPING.
    assert sm.current == State.PROCESSING


def test_debounce_applies_only_to_hotkey_not_transition() -> None:
    """Programmatic transitions (LISTENING -> PROCESSING) are not debounced,
    only the hotkey toggle_wake path is."""
    sm = StateMachine(debounce_seconds=1.0)

    # Rapid programmatic transitions should NOT be swallowed by debounce.
    sm.transition(State.LISTENING, "a")
    sm.transition(State.PROCESSING, "b")
    assert sm.current == State.PROCESSING

    # But toggle_wake should be debounced.
    sm.toggle_wake()
    assert sm.current == State.SLEEPING

    sm.toggle_wake()  # immediate second press ignored by debounce
    assert sm.current == State.SLEEPING

    time.sleep(1.1)
    sm.toggle_wake()
    assert sm.current == State.LISTENING


def test_get_state_returns_current() -> None:
    """get_state() returns the current state thread-safely."""
    sm = StateMachine(debounce_seconds=0)
    assert sm.get_state() == State.SLEEPING
    sm.transition(State.PROCESSING, "thinking")
    assert sm.get_state() == State.PROCESSING


def test_transition_if_succeeds_when_state_matches() -> None:
    """transition_if() transitions when current state matches expected."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "wake")
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    assert sm.get_state() == State.PROCESSING


def test_transition_if_fails_when_state_mismatches() -> None:
    """transition_if() returns False and does not change state on mismatch."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.PROCESSING, "thinking")
    assert not sm.transition_if(State.LISTENING, State.SLEEPING)
    assert sm.get_state() == State.PROCESSING


def test_wake_id_increments_on_listening() -> None:
    """get_wake_id() increments on every SLEEPING -> LISTENING transition."""
    sm = StateMachine(debounce_seconds=0)
    first = sm.get_wake_id()
    sm.transition(State.LISTENING, "wake")
    assert sm.get_wake_id() == first + 1
    sm.transition(State.PROCESSING, "think")
    assert sm.get_wake_id() == first + 1  # no change on non-listening transition
    sm.transition(State.LISTENING, "wake again")
    assert sm.get_wake_id() == first + 2


def test_on_listening_callback_fires() -> None:
    """set_on_listening() callback fires on transition to LISTENING."""
    sm = StateMachine(debounce_seconds=0)
    sm.transition(State.LISTENING, "initial wake")
    calls = []
    sm.set_on_listening(lambda: calls.append("listening"))

    sm.transition(State.SLEEPING, "sleep")
    assert calls == []
    sm.toggle_wake()  # SLEEPING -> LISTENING triggers on_listening
    assert calls == ["listening"]


def test_transition_if_increments_wake_id() -> None:
    """transition_if() to LISTENING increments the wake id."""
    sm = StateMachine(debounce_seconds=0)
    before = sm.get_wake_id()
    sm.transition(State.LISTENING, "wake")
    assert sm.transition_if(State.LISTENING, State.PROCESSING)
    assert sm.transition_if(State.PROCESSING, State.LISTENING)
    assert sm.get_wake_id() == before + 2


# ---------------------------------------------------------------------------
# Step 11: hotkey re-registration
# ---------------------------------------------------------------------------

def test_is_hotkey_registered_reflects_state() -> None:
    """is_hotkey_registered() tracks register/unregister."""
    with patch("keyboard.add_hotkey"), patch("keyboard.remove_hotkey"):
        sm = StateMachine()
        assert sm.is_hotkey_registered() is False
        sm.register_hotkey("ctrl+alt+j")
        assert sm.is_hotkey_registered() is True
        sm.unregister_hotkey()
        assert sm.is_hotkey_registered() is False


def test_reregister_hotkey_success_replaces_key() -> None:
    """reregister_hotkey() removes the old key and registers the new one."""
    with patch("keyboard.add_hotkey") as mock_add, \
         patch("keyboard.remove_hotkey") as mock_remove:
        sm = StateMachine()
        sm.register_hotkey("ctrl+alt+j")
        sm.reregister_hotkey("ctrl+shift+j")

        assert sm._hotkey == "ctrl+shift+j"
        assert sm.is_hotkey_registered() is True
        mock_remove.assert_called_once_with("ctrl+alt+j")
        mock_add.assert_any_call("ctrl+shift+j", sm.toggle_wake)


def test_reregister_hotkey_failure_rolls_back() -> None:
    """On failure the old hotkey is re-registered and still active."""
    added: list[str] = []

    def fake_add(hotkey, callback):
        added.append(hotkey)
        if hotkey == "bad+key":
            raise OSError("conflict")

    with patch("keyboard.add_hotkey", side_effect=fake_add), \
         patch("keyboard.remove_hotkey"):
        sm = StateMachine()
        sm.register_hotkey("ctrl+alt+j")
        with pytest.raises(RuntimeError):
            sm.reregister_hotkey("bad+key")

        assert sm._hotkey == "ctrl+alt+j"
        assert sm.is_hotkey_registered() is True
        # Initial registration + rollback re-add.
        assert added.count("ctrl+alt+j") == 2


def test_reregister_hotkey_failure_without_previous_leaves_unregistered() -> None:
    """No previous hotkey + failed registration = still unregistered."""
    with patch("keyboard.add_hotkey", side_effect=OSError("conflict")):
        sm = StateMachine()
        with pytest.raises(RuntimeError):
            sm.reregister_hotkey("ctrl+alt+j")
        assert sm.is_hotkey_registered() is False
        assert sm._hotkey is None


def test_reregister_hotkey_failure_message_mentions_conflict() -> None:
    """The error message points at hotkey conflicts, like register_hotkey."""
    def fake_add(hotkey, callback):
        if hotkey == "bad+key":
            raise OSError("conflict")

    with patch("keyboard.add_hotkey", side_effect=fake_add), \
         patch("keyboard.remove_hotkey"):
        sm = StateMachine()
        sm.register_hotkey("ctrl+alt+j")
        try:
            sm.reregister_hotkey("bad+key")
        except RuntimeError as exc:
            assert "Failed to register global hotkey" in str(exc)
            assert "conflict" in str(exc).lower()
        else:  # pragma: no cover - we expect an exception
            raise AssertionError("Expected RuntimeError")


# ---------------------------------------------------------------------------
# Step 12: callback failures cannot break the state machine
# ---------------------------------------------------------------------------

def test_sleep_callback_exception_does_not_break_transition() -> None:
    """A raising on_sleep callback must not prevent entering SLEEPING."""
    sm = StateMachine(debounce_seconds=0)

    def _boom():
        raise RuntimeError("cue failed")

    sm.set_on_sleep(_boom)
    sm.transition(State.LISTENING, "wake")
    sm.transition(State.SLEEPING, "sleep")

    assert sm.get_state() == State.SLEEPING


def test_toggle_survives_callback_exception() -> None:
    """A raising wake/sleep callback must not break the hotkey toggle."""
    sm = StateMachine(debounce_seconds=0)
    sm.set_on_wake(lambda: 1 / 0)

    sm.toggle_wake()  # SLEEPING -> LISTENING
    assert sm.get_state() == State.LISTENING

    sm.set_on_sleep(lambda: 1 / 0)
    sm.toggle_wake()  # LISTENING -> SLEEPING
    assert sm.get_state() == State.SLEEPING
