"""Manual demo for the HUD (Step 6).

A fake producer posts events to the HUD's queue, cycling through all four
states, injecting heard/result text (including a very long string),
triggering an error, and showing/clearing a confirmation. Run by eye:

    python tests/hud_demo.py

Close the window or press Ctrl+C to exit.
"""

import queue
import sys
import threading
import time
from pathlib import Path

# Allow running this file directly: add the project root to sys.path so
# the ``core`` and ``ui`` packages are importable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.listener import MessageEvent, RecognitionEvent, ResultKind
from core.state_machine import State, StateEvent, ConfirmEvent, ConfirmClearedEvent
from ui.hud import HUD


def main() -> None:
    event_queue = queue.Queue()
    hud = HUD(event_queue)
    hud.show()

    print("=" * 60, flush=True)
    print("HUD demo running. Window should be visible bottom-right.", flush=True)
    print("Watch for: ring changes, text updates, error flash, confirm panel.", flush=True)
    print("Close the window or press Ctrl+C to exit.", flush=True)
    print("=" * 60, flush=True)

    posted = []

    def post(event) -> None:
        event_queue.put(event)
        posted.append(event)
        print(f"[EVENT] {type(event).__name__}: {getattr(event, 'state', getattr(event, 'question', getattr(event, 'text', '')))}", flush=True)

    def watch_answer_queue() -> None:
        """Print anything that lands on the answer queue (yes/no/cancelled)."""
        while not hud._shutdown:
            try:
                item = hud.answer_queue.get(timeout=0.5)
                print(f"[ANSWER QUEUE] {item!r}")
            except queue.Empty:
                continue

    threading.Thread(target=watch_answer_queue, daemon=True).start()

    t0 = time.monotonic()

    def post(event) -> None:
        event_queue.put(event)
        posted.append(event)

    t0 = time.monotonic()

    def schedule(delay_sec, fn):
        hud.root.after(int(delay_sec * 1000), fn)

    # ---- Scripted sequence ----------------------------------------------
    # 0.0 s   : SLEEPING (initial)
    # 3.0 s   : LISTENING + heard text
    # 6.0 s   : PROCESSING + status
    # 9.0 s   : SPEAKING + result
    # 12.0 s  : very long heard string
    # 15.0 s  : ERROR flash (previous = PROCESSING)
    # 18.0 s  : back to PROCESSING (restore after error)
    # 21.0 s  : confirmation panel shown
    # 26.0 s  : confirmation cleared
    # 29.0 s  : back to SLEEPING (hides panel if still visible)
    # then cycles LISTENING -> PROCESSING -> SPEAKING -> SLEEPING

    schedule(3.0, lambda: post(
        StateEvent(State.LISTENING, State.SLEEPING, "Wake")))
    schedule(3.2, lambda: post(
        RecognitionEvent(ResultKind.SPEECH, text="turn on the lights")))
    schedule(3.2, lambda: post(
        MessageEvent(text="Listening...", slot="status", kind="info")))

    schedule(6.0, lambda: post(
        StateEvent(State.PROCESSING, State.LISTENING, "Thinking")))
    schedule(6.0, lambda: post(
        MessageEvent(text="Thinking about your request...", slot="status", kind="info")))

    schedule(9.0, lambda: post(
        StateEvent(State.SPEAKING, State.PROCESSING, "Speaking reply")))
    schedule(9.0, lambda: post(
        MessageEvent(text="I've turned on the lights.", slot="status", kind="info")))

    schedule(12.0, lambda: post(
        RecognitionEvent(ResultKind.SPEECH,
                         text="A very long string " * 18)))

    schedule(15.0, lambda: post(
        StateEvent(State.ERROR, State.PROCESSING, "Demo error flash")))

    schedule(18.0, lambda: post(
        StateEvent(State.PROCESSING, State.ERROR, "Resumed after error")))
    schedule(18.0, lambda: post(
        MessageEvent(text="Resumed after error.", slot="status", kind="info")))

    schedule(21.0, lambda: post(
        ConfirmEvent("Delete file foo.txt?", 5.0)))

    schedule(26.0, lambda: post(ConfirmClearedEvent()))

    schedule(29.0, lambda: post(
        StateEvent(State.SLEEPING, State.PROCESSING, "Sleep")))

    # ---- Keep cycling afterwards ---------------------------------------
    states = [State.LISTENING, State.PROCESSING, State.SPEAKING, State.SLEEPING]
    idx = [0]

    def cycle() -> None:
        if hud._shutdown:
            return
        st = states[idx[0] % len(states)]
        prev = states[(idx[0] - 1) % len(states)]
        idx[0] += 1
        post(StateEvent(st, prev, "Demo cycle"))

        if st == State.LISTENING:
            post(RecognitionEvent(ResultKind.SPEECH, text="heard phrase"))
            post(MessageEvent(text="Listening...", slot="status", kind="info"))
        elif st == State.PROCESSING:
            post(MessageEvent(text="Processing...", slot="status", kind="info"))
        elif st == State.SPEAKING:
            post(MessageEvent(text="Speaking reply.", slot="status", kind="info"))

        hud.root.after(3000, cycle)

    schedule(32.0, cycle)

    try:
        hud.run()
    except KeyboardInterrupt:
        pass
    finally:
        print("Demo stopped.")


if __name__ == "__main__":
    main()
