"""JARVIS Voice Assistant — entry point.

Wires together the state machine, listener, recogniser, LLM layer,
tool executor, feedback engine, HUD and logger.
"""

from core.state_machine import StateMachine
from core.listener import Listener
from core.recognizer import Recognizer
from core.feedback import Feedback
from core.logger import Logger
from ui.hud import HUD

import config


def main() -> None:
    """Boot the application and start the main loop."""
    raise NotImplementedError("main.py wiring is not implemented yet.")


if __name__ == "__main__":
    main()
