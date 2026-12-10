"""Console demo for Step 3: State Machine and Hotkey.

Prints state changes as they happen. Press the global hotkey
(ctrl+alt+j by default) to toggle SLEEPING <-> LISTENING from any state.

The demo auto-advances through the pipeline LISTENING -> PROCESSING ->
SPEAKING -> LISTENING, but only when Jarvis is not sleeping. If you put
Jarvis to sleep with the hotkey, the auto-advance stops and waits for
you to wake him again.

Run:
    python demo_state_machine.py

Then press ctrl+alt+j a few times. Press Ctrl+C to exit.
"""

import signal
import time

from core.listener import MessageEvent, RecognitionEvent
from core.state_machine import State, StateEvent, StateMachine


def main() -> None:
    sm = StateMachine()

    state_enter_time = time.monotonic()

    def on_event() -> None:
        """Drain the queue, print each state change or recognition result."""
        nonlocal state_enter_time
        while not sm.event_queue.empty():
            event = sm.event_queue.get_nowait()
            if isinstance(event, RecognitionEvent):
                print(
                    f"[{time.strftime('%H:%M:%S')}] "
                    f"RECOGNITION: kind={event.kind.value} "
                    f"text={event.text!r} latency={event.latency_ms}ms"
                )
            elif isinstance(event, MessageEvent):
                print(
                    f"[{time.strftime('%H:%M:%S')}] "
                    f"MESSAGE [{event.slot}/{event.kind}]: {event.text}"
                )
            elif isinstance(event, StateEvent):
                print(
                    f"[{time.strftime('%H:%M:%S')}] "
                    f"{event.previous.name} -> {event.state.name}  ({event.message})"
                )
        state_enter_time = time.monotonic()

    # Print initial state
    print(f"Initial state: {sm.current.name}")
    print("Hotkey: ctrl+alt+j (toggle SLEEPING <-> LISTENING)")
    print(
        "Auto-advance: LISTENING -> PROCESSING -> SPEAKING -> LISTENING "
        "(stops while sleeping)."
    )
    print("Press Ctrl+C to exit.\n")

    sm.register_hotkey()

    running = True

    def stop(signum, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop)

    LISTEN_DURATION = 4.0
    PROCESS_DURATION = 4.0
    SPEAK_DURATION = 4.0

    try:
        while running:
            on_event()

            # Only auto-advance when not sleeping. The hotkey can put us
            # to sleep at any time; we stay there until woken again.
            if sm.current == State.SLEEPING:
                time.sleep(0.1)
                continue

            now = time.monotonic()
            elapsed_in_state = now - state_enter_time

            if (
                sm.current == State.LISTENING
                and elapsed_in_state >= LISTEN_DURATION
            ):
                sm.transition(State.PROCESSING, "Simulated processing")
            elif (
                sm.current == State.PROCESSING
                and elapsed_in_state >= PROCESS_DURATION
            ):
                sm.transition(State.SPEAKING, "Simulated speaking")
            elif (
                sm.current == State.SPEAKING
                and elapsed_in_state >= SPEAK_DURATION
            ):
                sm.transition(State.LISTENING, "Simulated listen again")

            time.sleep(0.1)
    finally:
        sm.unregister_hotkey()
        print("\nDemo stopped.")


if __name__ == "__main__":
    main()
