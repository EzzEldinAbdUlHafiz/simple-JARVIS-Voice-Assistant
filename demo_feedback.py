"""Console demo for Step 5: Feedback (Speech and Audio Cues).

Starts the state machine, a Google recogniser, a microphone source, the
background listening loop and the feedback engine. Press ctrl+alt+j to wake
Jarvis, then speak — Jarvis repeats "You said: <text>".

The wake chime plays on SLEEPING -> LISTENING, the sleep tone on
LISTENING -> SLEEPING, and a soft error tone on an error flash. A forced
error can be triggered by disconnecting the internet (service failure) or
mumbling (unintelligible).

Run:
    python demo_feedback.py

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
from core.feedback import Feedback
from core.result_handler import ResultHandler
import config


def main() -> None:
    sm = StateMachine(debounce_seconds=0)
    recognizer = GoogleRecognizer()
    mic = MicrophoneSource(recognizer)
    feedback = Feedback()
    queue = sm.event_queue  # Shared queue used by state machine and loop.

    spoken: list[str] = []
    messages: list[str] = []

    def publish(event) -> None:
        messages.append(event.text)

    handler = ResultHandler(publish=publish, demo_mode=True)

    loop = ListeningLoop(sm, mic, queue, feedback=feedback, handler=handler)

    # Wire the result handler into the speaking flow via the loop.
    # (ListeningLoop already calls handler.handle() and feedback.speak().)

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
            else:
                print(
                    f"[{time.strftime('%H:%M:%S')}] "
                    f"MESSAGE [{event.slot}/{event.kind}]: {event.text}"
                )

    def _print_recognition(event: RecognitionEvent) -> None:
        ts = time.strftime("%H:%M:%S")
        if event.kind == ResultKind.SPEECH:
            print(f"[{ts}] HEARD: {event.text!r}  ({event.latency_ms}ms)")
        elif event.kind == ResultKind.SILENCE:
            pass  # Silence prints nothing.
        elif event.kind == ResultKind.UNINTELLIGIBLE:
            print(f"[{ts}] UNINTELLIGIBLE: {event.error_detail}")
        elif event.kind == ResultKind.SERVICE_FAILURE:
            print(f"[{ts}] SERVICE FAILURE: {event.error_detail}")
        elif event.kind == ResultKind.MIC_ERROR:
            print(f"[{ts}] MIC ERROR: {event.error_detail}")

    # Wake cue on SLEEPING -> LISTENING only (via set_on_wake).
    sm.set_on_wake(feedback.play_wake_cue)
    # Sleep cue on SLEEPING transitions, plus silence Jarvis immediately
    # (Step 12-style). Chained because set_on_sleep holds a single callback.
    sm.set_on_sleep(lambda: (feedback.play_sleep_cue(), feedback.cancel()))
    # Error cue on ERROR flash.
    sm.set_on_error(feedback.play_error_cue)

    print(f"App data dir: {config.APP_DATA_DIR}")
    print(f"Cue dir: {config.APP_DATA_DIR / 'cues'}")
    print(f"Initial state: {sm.get_state().name}")
    print("Hotkey: ctrl+alt+j (toggle SLEEPING <-> LISTENING)")
    print("Wake Jarvis, then speak — Jarvis repeats 'You said: <text>'.")
    print("Disconnect internet or mumble to trigger error messages.")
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
        feedback.stop()
        print("\nDemo stopped.")


if __name__ == "__main__":
    main()
