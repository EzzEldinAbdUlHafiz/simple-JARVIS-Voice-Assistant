"""Console demo for Step 4: Speech Recognition.

Starts the state machine, a Google recogniser, a microphone source, and
the background listening loop. Press ctrl+alt+j to wake Jarvis, then speak
a sentence. The transcript is printed. Silence prints nothing. The other
kinds print one clear line each.

Run:
    python demo_listener.py

Press Ctrl+C to exit.
"""

import signal
import sys
import time

from core.listener import (
    MicrophoneSource,
    RecognitionEvent,
    ResultKind,
    ListeningLoop,
)
from core.recognizer import GoogleRecognizer
from core.state_machine import State, StateEvent, StateMachine
import config


def main() -> None:
    sm = StateMachine()
    recognizer = GoogleRecognizer()
    mic = MicrophoneSource(recognizer)
    queue = sm.event_queue  # Shared queue used by both state machine and loop.

    loop = ListeningLoop(sm, mic, queue)

    def on_event() -> None:
        """Drain the queue and print events."""
        while not queue.empty():
            event = queue.get_nowait()
            if isinstance(event, RecognitionEvent):
                _print_recognition(event)
            elif isinstance(event, StateEvent):
                print(
                    f"[{time.strftime('%H:%M:%S')}] "
                    f"{event.previous.name} -> {event.state.name}  ({event.message})"
                )

    def _print_recognition(event: RecognitionEvent) -> None:
        ts = time.strftime("%H:%M:%S")
        if event.kind == ResultKind.SPEECH:
            print(f"[{ts}] HEARD: {event.text!r}  ({event.latency_ms}ms)")
        elif event.kind == ResultKind.SILENCE:
            pass  # Silence prints nothing (no transcript to show).
        elif event.kind == ResultKind.UNINTELLIGIBLE:
            print(f"[{ts}] UNINTELLIGIBLE: {event.error_detail}")
        elif event.kind == ResultKind.SERVICE_FAILURE:
            print(f"[{ts}] SERVICE FAILURE: {event.error_detail}")
        elif event.kind == ResultKind.MIC_ERROR:
            print(f"[{ts}] MIC ERROR: {event.error_detail}")

    print(f"App data dir: {config.APP_DATA_DIR}")
    print(f"Calibration path: {config.CALIBRATION_PATH}")
    print(f"Log path: {config.LOG_PATH}")
    print(f"Initial state: {sm.get_state().name}")
    print("Hotkey: ctrl+alt+j (toggle SLEEPING <-> LISTENING)")
    print("Wake Jarvis, then speak a sentence.")
    print("Press Ctrl+C to exit.\n")

    sm.register_hotkey()
    loop.start()

    running = True

    def stop(signum, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop)

    try:
        while running:
            on_event()
            time.sleep(0.05)
    finally:
        loop.stop()
        sm.unregister_hotkey()
        print("\nDemo stopped.")


if __name__ == "__main__":
    main()
