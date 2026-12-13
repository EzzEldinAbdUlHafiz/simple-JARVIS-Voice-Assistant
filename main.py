"""JARVIS Voice Assistant — entry point.

Wires together the state machine, listener, recogniser, feedback engine,
logger, LLM layer, and HUD.

Threading model (per the build guide ground rules):

* tkinter/customtkinter run on the **main thread** only. The HUD owns the
  main thread and runs ``root.mainloop()``.
* The listening loop, the pyttsx3 feedback worker and the global-hotkey
  registration run in **background threads**.
* Background threads talk to the HUD **only through the shared event
  queue** (``queue.put``). They never touch widgets.

Startup order:

1. Load settings (hotkey, provider) from %APPDATA%/Jarvis/settings.json.
2. Create the HUD first so any startup error can surface on it.
3. Build the state machine, listener, recogniser, feedback and logger.
4. Build the tool registry and LLM provider; wire the LLM processor into
   the listening loop.
5. Wire callbacks (sleep/wake/error cues) and the setup wizard / settings
   window (gear icon).
6. Show the HUD and schedule a startup callback on the mainloop:
   session mode runs a self-check, a first run shows the five-step wizard
   (skippable), then the global hotkey is registered and the listening
   loop starts.
7. Run ``mainloop()`` on the main thread.

Shutdown (window close): close the wizard, unregister the hotkey, stop
the listener and TTS threads, then destroy the window.
"""

import argparse
import logging
import queue

from core.listener import (
    MicrophoneSource,
    ListeningLoop,
)
from core.logger import Logger
from core.recognizer import GoogleRecognizer
from core.result_handler import ResultHandler
from core.settings import SettingsStore
from core.state_machine import StateMachine
from core.feedback import Feedback
from core.llm import GeminiProvider, NIMProvider, LLMProcessor
from core.tools import (
    answer,
    apps,
    brightness,
    media,
    notes,
    timers,
    time_date,
    type_text,
    volume,
    web,
)
from core.tools.executor import Executor
from core.tools.registry import Registry, Tool
from core.tools.timers import timer_manager
from ui.hud import HUD
from ui.setup_wizard import SetupWizard

import config


def _build_registry() -> Registry:
    """Build the tool registry with all tools from the fixed risk table.

    Handlers are stubs for Step 7; real implementations are added in
    Steps 8–10. The registry exists so the LLM can validate plans against
    known tools and their typed argument schemas.
    """
    registry = Registry()

    # Tool schemas (argument name -> JSON type). Required fields listed
    # per tool. These are refined in Steps 8–10 when handlers are built.
    schemas = {
        "open_app": {
            "properties": {"name": {"type": "str"}},
            "required": ["name"],
        },
        "close_app": {
            "properties": {"name": {"type": "str"}},
            "required": ["name"],
        },
        "set_volume": {
            "properties": {"percentage": {"type": "int"}},
            "required": ["percentage"],
        },
        "adjust_volume": {
            "properties": {"delta": {"type": "int"}},
            "required": ["delta"],
        },
        "set_brightness": {
            "properties": {"percentage": {"type": "int"}},
            "required": ["percentage"],
        },
        "web_search": {
            "properties": {"query": {"type": "str"}},
            "required": ["query"],
        },
        "set_timer": {
            "properties": {
                "minutes": {
                    "type": "number",
                    "description": "Timer length in minutes. Fractions allowed (e.g. 0.5 = 30 seconds).",
                },
                "seconds": {
                    "type": "number",
                    "description": "Timer length in seconds (alternative to minutes, e.g. 10 for ten seconds).",
                },
            },
            "required": [],
        },
        "set_reminder": {
            "properties": {
                "minutes": {
                    "type": "number",
                    "description": "Reminder length in minutes. Fractions allowed (e.g. 0.5 = 30 seconds).",
                },
                "message": {"type": "str"},
            },
            "required": ["minutes", "message"],
        },
        "get_time_date": {
            "properties": {},
            "required": [],
        },
        "answer": {
            "properties": {"question": {"type": "str"}},
            "required": ["question"],
        },
        "voice_note": {
            "properties": {},
            "required": [],
        },
        "media_control": {
            "properties": {"action": {"type": "str"}},
            "required": ["action"],
        },
        "type_text": {
            "properties": {"text": {"type": "str"}},
            "required": ["text"],
        },
    }

    def _stub_handler(tool_name: str):
        def handler(arguments: dict) -> str:
            """Stub tool handler — real implementation added in Step 10."""
            return f"Stub: {tool_name} with {arguments}"

        return handler

    # Tool descriptions for the LLM system prompt. Written with the words a
    # user actually says, so the LLM maps commands like "exit notepad" or
    # "quit chrome" to the right tool.
    descriptions = {
        "open_app": "open or launch an application by name (e.g. chrome, notepad, word, spotify)",
        "close_app": "close, exit or quit an application by name (e.g. close notepad, exit chrome)",
        "set_volume": "set the system volume to a percentage from 0 to 100",
        "adjust_volume": "raise or lower the system volume by a percentage amount",
        "set_brightness": "set the screen brightness to a percentage from 0 to 100",
        "web_search": "search the web in the default browser for a query",
        "set_timer": "start a countdown timer for a number of minutes or seconds",
        "set_reminder": "start a reminder that speaks a message after a number of minutes",
        "get_time_date": "tell the current time and date from the system clock",
        "answer": "answer a simple general-knowledge question in one or two sentences",
        "voice_note": "record a spoken voice note from the microphone and save it as an MP3 audio file",
        "media_control": "control media playback: play, pause, next or previous track",
        "type_text": "type given text into Notepad (or Word) after asking the user first",
    }

    # Real handlers for Step 9 (priority) tools.
    step9_handlers = {
        "open_app": apps.open_app,
        "close_app": apps.close_app,
        "set_volume": volume.set_volume,
        "adjust_volume": volume.adjust_volume,
        "set_brightness": brightness.set_brightness,
        "web_search": web.web_search,
        "set_timer": timers.set_timer_handler,
        "set_reminder": timers.set_reminder_handler,
    }

    # Real handlers for Step 10 (remaining) tools.
    step10_handlers = {
        "get_time_date": time_date.get_time_date,
        "answer": answer.answer,
        "voice_note": notes.voice_note,
        "media_control": media.media_control,
        "type_text": type_text.type_text,
    }

    for name, tier in config.RISK_TABLE.items():
        schema = schemas.get(name, {"properties": {}, "required": []})
        description = descriptions.get(
            name, f"{name.replace('_', ' ')} tool"
        )
        handler = (
            step10_handlers.get(name)
            or step9_handlers.get(name)
            or _stub_handler(name)
        )
        registry.register(
            Tool(
                name=name,
                schema=schema,
                description=description,
                handler=handler,
            )
        )

    return registry


def _build_llm_provider(registry: Registry, provider_name: str | None = None):
    """Build the LLM provider for ``provider_name`` (default config)."""
    name = provider_name or getattr(config, "LLM_PROVIDER", "gemini")
    if name == "nim":
        return NIMProvider(registry=registry)
    return GeminiProvider(registry=registry)


def _parse_args():
    """Parse command line arguments (session mode for pilot testing)."""
    parser = argparse.ArgumentParser(description="JARVIS voice assistant")
    parser.add_argument(
        "--session",
        action="store_true",
        help="Skip the setup wizard and run a quick self-check instead "
             "(key works, mic works, hotkey registered).",
    )
    return parser.parse_args()


class _LlmWithExecutor:
    """Wraps LLMProcessor to add Step 8 risk authorization + execution.

    After the LLM returns a valid plan, the executor checks the risk
    tier: safe runs directly, confirm asks the user (voice or HUD
    buttons, 10s timeout), blocked is refused. The LLM's own ``speech``
    line is spoken for safe/confirmed plans; refusal messages are spoken
    for blocked/cancelled plans.

    Confirmation is asynchronous: ``authorize()`` returns ``"awaiting"``
    when a confirm-tier plan needs user go/no-go. The confirmation
    question is spoken by the executor and the HUD panel is shown. The
    listening loop then captures a voice yes/no answer and calls
    :meth:`continue_after_confirmation` to proceed or refuse.
    """

    def __init__(self, processor: LLMProcessor, executor: Executor) -> None:
        self._processor = processor
        self._executor = executor
        self._pending_plan: Plan | None = None  # plan awaiting confirmation

    def set_provider(self, provider) -> None:
        """Swap the LLM provider at runtime (settings change)."""
        self._processor.set_provider(provider)

    def process(self, text: str) -> str | None:
        """Interpret text via the LLM, then authorize + execute the plan.

        Returns the line to speak, or None if nothing should be spoken
        (e.g. confirmation is pending — the question was already spoken).
        """
        line = self._processor.process(text)
        if line is None:
            return None

        plan = self._processor.last_plan
        if plan is None:
            return line

        decision = self._executor.authorize(plan.steps)
        if decision == "proceed":
            # Run the tools; prefer actual tool results so system/LLM output
            # (time, date, answers, notes) is spoken, falling back to the
            # LLM's speech line when results are empty.
            results = self._executor.execute_steps(plan.steps)
            if results:
                return "; ".join(results)
            return line
        if decision == self._executor.AWAITING:
            # Confirmation pending: question already spoken, HUD panel shown.
            # Store the plan so the listening loop can continue after the
            # user answers yes/no by voice or button.
            self._pending_plan = plan
            return None
        # Refusal (blocked or cancelled): speak the refusal message.
        return decision

    def continue_after_confirmation(self, answer: str) -> str | None:
        """Continue a plan after the user answers a confirmation.

        Called by the listening loop when it captures a voice yes/no
        answer (or after HUD button click / timeout resolves the
        confirmation).

        Parameters
        ----------
        answer:
            ``"yes"`` or ``"no"``.

        Returns
        -------
        str | None:
            The speech line to speak (plan result or refusal), or None
            if no confirmation was pending.
        """
        plan = self._pending_plan
        if plan is None:
            return None
        self._pending_plan = None

        steps = plan.steps
        speech_line = plan.speech
        return self._executor.resolve_and_proceed(answer, steps, speech_line)


def main() -> None:
    """Boot the application and start the main loop."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger(__name__)

    args = _parse_args()
    session_mode = args.session or getattr(config, "SESSION_MODE", False)

    # Step 11: user settings (hotkey, provider) from %APPDATA%\Jarvis\settings.json.
    settings_store = SettingsStore(config.SETTINGS_PATH)
    settings = settings_store.load()

    # Shared thread-safe event queue: state machine publishes, HUD consumes.
    event_queue = queue.Queue()

    # 1. HUD first (main thread). Startup errors surface on the HUD.
    hud = HUD(event_queue)
    hud.set_hotkey_label(settings.hotkey)

    # 2. State machine.
    sm = StateMachine(event_queue=event_queue, debounce_seconds=0.3)

    # 3. Tool registry + LLM layer (provider from settings).
    registry = _build_registry()
    provider = _build_llm_provider(registry, settings.llm_provider)

    # 4. Services.
    logger = Logger(log_path=config.LOG_PATH)
    recognizer = GoogleRecognizer()
    mic = MicrophoneSource(recognizer)
    feedback = Feedback(logger=logger)

    # Step 9: wire the timer manager so timers can speak and publish HUD alerts.
    timer_manager.configure(
        feedback=feedback,
        publish=lambda event: event_queue.put(event),
    )

    # LLM processor: interprets recognised speech, validates plans, and
    # returns the line to speak. Publishes HUD messages on the event queue.
    llm_processor = LLMProcessor(
        provider=provider,
        registry=registry,
        logger=logger,
        publish=lambda event: event_queue.put(event),
    )

    # Step 8: tool executor with risk-tier gating and confirmation.
    # Wraps the LLM processor so plans are authorized before execution.
    # Confirmation is asynchronous: the executor sets a pending confirmation
    # on the state machine and the listening loop captures voice yes/no.
    executor = Executor(
        registry=registry,
        feedback=feedback,
        publish=lambda event: event_queue.put(event),
        answer_queue=hud.answer_queue,
        state_machine=sm,
    )
    llm_with_executor = _LlmWithExecutor(llm_processor, executor)

    # Step 11: live provider swap when the settings window changes it.
    def _apply_provider(name: str) -> None:
        new_provider = _build_llm_provider(registry, name)
        llm_with_executor.set_provider(new_provider)
        log.info("LLM provider switched to %s.", name)

    # Result handler maps recognition results -> HUD status messages.
    def publish(message) -> None:
        event_queue.put(message)

    handler = ResultHandler(publish=publish)

    # 5. Listening loop (background thread), with the LLM processor so
    #    recognised speech is interpreted and spoken back.
    loop = ListeningLoop(
        sm,
        mic,
        event_queue,
        logger=logger,
        feedback=feedback,
        handler=handler,
        llm_processor=llm_with_executor,
    )

    # 6. Audio-cue callbacks wired to state-machine transitions.
    sm.set_on_sleep(lambda: (feedback.play_sleep_cue(), feedback.cancel()))
    sm.set_on_wake(feedback.play_wake_cue)
    sm.set_on_error(feedback.play_error_cue)

    # 7. Step 11: setup wizard / settings window (gear icon).
    wizard = SetupWizard(
        hud,
        mic=mic,
        feedback=feedback,
        state_machine=sm,
        settings_store=settings_store,
        apply_provider=_apply_provider,
    )

    # 8. HUD close handler — shutdown order.
    def on_close() -> None:
        wizard.close()
        sm.unregister_hotkey()
        loop.stop(timeout=5.0)
        feedback.stop()

    hud.on_close = on_close
    hud.on_settings = wizard.open_settings

    loop_started = False

    # 9. Startup sequence, run on the main thread once the mainloop is up.
    #    The wizard runs BEFORE the real hotkey is registered, so its
    #    temporary hotkey test cannot conflict with the live one.
    def _startup() -> None:
        nonlocal loop_started
        nonlocal settings
        if loop_started:
            return
        if session_mode:
            hotkey_ok = True
            try:
                sm.register_hotkey(settings.hotkey)
            except RuntimeError as exc:
                hotkey_ok = False
                log.error("Hotkey registration failed: %s", exc)
            results = wizard.session_self_check(hotkey_registered=hotkey_ok)
            wizard.show_self_check(results)
        else:
            if wizard.is_first_run():
                wizard.run_wizard()  # modal; skippable with a warning
                # The wizard may have saved a new hotkey.
                settings = settings_store.load()
            try:
                sm.register_hotkey(settings.hotkey)
            except RuntimeError as exc:
                log.error("Hotkey registration failed: %s", exc)
                wizard.show_hotkey_registration_error(exc)
        hud.set_hotkey_label(settings.hotkey)
        loop.start()
        loop_started = True

    # 10. Show the HUD and run the tkinter main loop on the main thread.
    hud.show()
    hud.root.after(50, _startup)
    hud.run()

    log.info("JARVIS shut down cleanly.")


if __name__ == "__main__":
    main()
