"""JARVIS Voice Assistant — entry point.

Wires together the state machine, listener, recogniser, feedback engine,
logger and HUD.

Threading model (per the build guide ground rules):

* tkinter/customtkinter run on the **main thread** only. The HUD owns the
  main thread and runs ``root.mainloop()``.
* The listening loop, the pyttsx3 feedback worker and the global-hotkey
  registration run in **background threads**.
* Background threads talk to the HUD **only through the shared event
  queue** (``queue.put``). They never touch widgets.

Startup order:

1. Create the HUD first so any startup error can surface on it.
2. Build the state machine, listener, recogniser, feedback and logger.
3. Wire callbacks (sleep/wake/error cues).
4. Register the global hotkey (the ``keyboard`` library invokes
   ``toggle_wake`` on its own thread; it only toggles the state machine
   and puts events on the queue).
5. Start the background services.
6. Show the HUD and run ``mainloop()`` on the main thread.

Shutdown (window close): set the shutdown flag, unregister the hotkey,
stop the listener and TTS threads, then destroy the window.
"""

import logging
import queue

from core.listener import (
    MicrophoneSource,
    ListeningLoop,
)
from core.logger import Logger
from core.recognizer import GoogleRecognizer
from core.result_handler import ResultHandler
from core.state_machine import StateMachine
from core.feedback import Feedback
from ui.hud import HUD

import config


def main() -> None:
    """Boot the application and start the main loop."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger(__name__)

    # Shared thread-safe event queue: state machine publishes, HUD consumes.
    event_queue = queue.Queue()

    # 1. HUD first (main thread). Startup errors surface on the HUD.
    hud = HUD(event_queue)

    # 2. State machine.
    sm = StateMachine(event_queue=event_queue, debounce_seconds=0.3)

    # 3. Services.
    logger = Logger(log_path=config.LOG_PATH)
    recognizer = GoogleRecognizer()
    mic = MicrophoneSource(recognizer)
    feedback = Feedback(logger=logger)

    # Result handler maps recognition results -> HUD status messages.
    def publish(message) -> None:
        event_queue.put(message)

    handler = ResultHandler(publish=publish)

    # 4. Listening loop (background thread).
    loop = ListeningLoop(
        sm, mic, event_queue, logger=logger, feedback=feedback, handler=handler
    )

    # 5. Audio-cue callbacks wired to state-machine transitions.
    sm.set_on_sleep(lambda: (feedback.play_sleep_cue(), feedback.cancel()))
    sm.set_on_wake(feedback.play_wake_cue)
    sm.set_on_error(feedback.play_error_cue)

    # 6. HUD close handler — shutdown order.
    def on_close() -> None:
        sm.unregister_hotkey()
        loop.stop(timeout=5.0)
        feedback.stop()

    hud.on_close = on_close

    # 7. Register the global hotkey. The keyboard library invokes
    #    sm.toggle_wake on its own thread; it only toggles the state
    #    machine and publishes events to the queue (thread-safe).
    sm.register_hotkey(config.DEFAULT_HOTKEY)

    # 8. Start background services. The feedback worker starts in its
    #    constructor; the listening loop thread starts here.
    loop.start()

    # 9. Show the HUD and run the tkinter main loop on the main thread.
    hud.show()
    hud.run()

    log.info("JARVIS shut down cleanly.")


if __name__ == "__main__":
    main()
