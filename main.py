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
    ListeningLoop,
    MessageEvent,
    MicrophoneSource,
    UnavailableMicrophoneSource,
)
from core.logger import Logger
from core.recognizer import GoogleRecognizer
from core.result_handler import ResultHandler
from core.settings import SettingsStore
from core.state_machine import State, StateMachine
from core.feedback import Feedback, NullFeedback
from core.crash import CrashReporter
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


log = logging.getLogger(__name__)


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


class _UnavailableProvider:
    """Fallback LLM provider used when construction fails.

    ``LLMProcessor`` catches the error and speaks the standard invalid
    response message, so the app stays usable.
    """

    def interpret(self, text):
        raise RuntimeError("LLM provider unavailable")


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


def _register_hotkey_with_fallback(
    state_machine, settings_store, preferred: str
) -> str | None:
    """Register ``preferred`` or the first working alternative.

    The hotkey is the only guaranteed stop mechanism, so a taken key must
    not leave Jarvis without one. The winning key is persisted when it
    differs from the preferred one. Returns the registered hotkey, or
    ``None`` when every candidate failed.
    """
    candidates = [preferred]
    for key in getattr(config, "HOTKEY_ALTERNATIVES", []):
        if key not in candidates:
            candidates.append(key)

    last_error = None
    for key in candidates:
        try:
            state_machine.register_hotkey(key)
        except Exception as exc:
            last_error = exc
            log.warning("Hotkey %r could not be registered: %s", key, exc)
            continue

        if key != preferred:
            try:
                current = settings_store.load()
                current.hotkey = key
                settings_store.save(current)
            except Exception:  # pragma: no cover - never crash
                log.warning("Could not persist fallback hotkey %r", key, exc_info=True)
            log.info("Using fallback hotkey %r.", key)
        return key

    if last_error is not None:
        log.error("No hotkey could be registered: %s", last_error)
    return None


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

    def __init__(
        self,
        processor: LLMProcessor,
        executor: Executor,
        state_machine=None,
    ) -> None:
        self._processor = processor
        self._executor = executor
        self._sm = state_machine
        self._pending_plan: Plan | None = None  # plan awaiting confirmation

    def set_provider(self, provider) -> None:
        """Swap the LLM provider at runtime (settings change)."""
        self._processor.set_provider(provider)

    def _cancelled(self) -> bool:
        """True when the user has stopped Jarvis since processing began.

        A hotkey press moves the state out of PROCESSING (usually to
        SLEEPING), which must prevent any not-yet-started action.
        """
        if self._sm is None:
            return False
        try:
            return self._sm.get_state() != State.PROCESSING
        except Exception:  # pragma: no cover - defensive
            return False

    def cancel_pending(self) -> None:
        """Drop a plan awaiting confirmation without executing it."""
        self._pending_plan = None

    def process(self, text: str) -> str | None:
        """Interpret text via the LLM, then authorize + execute the plan.

        Returns the line to speak, or None if nothing should be spoken
        (e.g. confirmation is pending — the question was already spoken).
        """
        line = self._processor.process(text)
        plan = self._processor.last_plan

        # No validated plan: the line is a chat reply or an error message.
        if plan is None:
            if isinstance(line, str) and line.strip():
                return line
            return None

        # The hotkey may have stopped Jarvis while the LLM was thinking.
        if self._cancelled():
            self.cancel_pending()
            return None

        try:
            decision = self._executor.authorize(plan.steps)
        except Exception:
            log.exception("Authorizing the plan failed")
            return config.MSG_TOOL_FAILED

        if decision == "proceed":
            # Re-check in case the hotkey landed during authorization.
            if self._cancelled():
                return None
            try:
                results = self._executor.execute_steps(plan.steps)
            except Exception:
                log.exception("Executing the plan failed")
                return config.MSG_TOOL_FAILED
            # Prefer actual tool results so system/LLM output (time, date,
            # answers, notes) is spoken, falling back to the LLM's speech
            # line when every result is empty.
            joined = "; ".join(
                str(r) for r in results if r is not None and str(r).strip()
            )
            if joined:
                return joined
            if isinstance(line, str) and line.strip():
                return line
            return None

        if decision == self._executor.AWAITING:
            # Confirmation pending: question already spoken, HUD panel shown.
            # Store the plan so the listening loop can continue after the
            # user answers yes/no by voice or button.
            if self._cancelled():
                try:
                    self._executor.cancel_confirmation()
                except Exception:  # pragma: no cover - defensive
                    pass
                self.cancel_pending()
                return None
            self._pending_plan = plan
            return None

        # Refusal (blocked or cancelled): speak the refusal message.
        if isinstance(decision, str) and decision.strip():
            return decision
        return config.MSG_TOOL_FAILED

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

        # If Jarvis was slept while the confirmation was open, do not
        # execute anything even if a late answer arrives.
        if self._sm is not None:
            try:
                if self._sm.get_state() != State.LISTENING:
                    self._executor.cancel_confirmation()
                    return None
            except Exception:  # pragma: no cover - defensive
                pass

        try:
            result = self._executor.resolve_and_proceed(
                answer, plan.steps, plan.speech
            )
        except Exception:
            log.exception("Resolving the confirmation failed")
            return config.MSG_TOOL_FAILED

        if isinstance(result, str) and result.strip():
            return result
        return None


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
    try:
        provider = _build_llm_provider(registry, settings.llm_provider)
    except Exception:
        log.exception("LLM provider construction failed")
        provider = _UnavailableProvider()
        event_queue.put(
            MessageEvent(config.MSG_INTERNAL_ERROR, slot="status", kind="error")
        )

    # 4. Services. Each can fail on a broken machine; degrade instead of
    #    crashing so the user can still see what is wrong and fix it.
    logger = Logger(log_path=config.LOG_PATH)
    recognizer = GoogleRecognizer()

    try:
        mic = MicrophoneSource(recognizer)
    except Exception as exc:
        log.exception("Microphone unavailable at startup")
        mic = UnavailableMicrophoneSource(str(exc))
        event_queue.put(
            MessageEvent(config.MSG_MIC_ERROR, slot="status", kind="error")
        )

    try:
        feedback = Feedback(logger=logger)
    except Exception:
        log.exception("Voice output unavailable at startup")
        feedback = NullFeedback()
        event_queue.put(
            MessageEvent(config.MSG_TTS_UNAVAILABLE, slot="status", kind="error")
        )

    # Step 9/12: wire the timer manager so timers can speak, publish HUD
    # alerts and enter SPEAKING while listening.
    timer_manager.configure(
        feedback=feedback,
        publish=lambda event: event_queue.put(event),
        state_machine=sm,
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
    llm_with_executor = _LlmWithExecutor(llm_processor, executor, state_machine=sm)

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
        answer_queue=hud.answer_queue,
    )

    # 6. Audio-cue callbacks wired to state-machine transitions.
    def _on_sleep() -> None:
        """Stop everything the hotkey should stop: cue, speech, pending work."""
        try:
            feedback.play_sleep_cue()
        except Exception:  # pragma: no cover - never crash
            log.warning("Sleep cue failed", exc_info=True)
        try:
            feedback.cancel()
        except Exception:  # pragma: no cover - never crash
            log.warning("Cancelling speech failed", exc_info=True)
        llm_with_executor.cancel_pending()
        executor.cancel_confirmation()

    sm.set_on_sleep(_on_sleep)
    sm.set_on_wake(feedback.play_wake_cue)
    sm.set_on_error(feedback.play_error_cue)

    # Let the voice-note tool discard a note if Jarvis was stopped mid-recording.
    notes.configure(state_machine=sm)

    # 7. Step 11: setup wizard / settings window (gear icon).
    wizard = SetupWizard(
        hud,
        mic=mic,
        feedback=feedback,
        state_machine=sm,
        settings_store=settings_store,
        apply_provider=_apply_provider,
    )

    # 8. Last-resort crash reporting for the main thread, background
    #    threads and Tk callbacks.
    crash = CrashReporter(
        publish=lambda event: event_queue.put(event),
        feedback=feedback,
        state_machine=sm,
        logger=log,
    )
    crash.install(hud.root)

    # 9. HUD close handler — idempotent, each step guarded so one failure
    #    cannot skip the rest of the shutdown.
    loop_started = False
    _closed = False

    def on_close() -> None:
        nonlocal _closed
        if _closed:
            return
        _closed = True

        steps = [
            ("wizard", wizard.close),
            ("confirmation", sm.clear_confirmation),
            ("timers", timer_manager.shutdown),
            ("hotkey", sm.unregister_hotkey),
            ("loop", lambda: loop.stop(timeout=5.0) if loop_started else None),
            ("feedback", feedback.stop),
        ]
        for label, step in steps:
            try:
                step()
            except Exception:
                log.exception("Shutdown step %r failed", label)

    hud.on_close = on_close
    hud.on_settings = wizard.open_settings

    # 10. Startup sequence, run on the main thread once the mainloop is up.
    #     The wizard runs BEFORE the real hotkey is registered, so its
    #     temporary hotkey test cannot conflict with the live one.
    def _startup() -> None:
        nonlocal loop_started
        nonlocal settings
        if loop_started or _closed:
            return

        # Hotkey: the only guaranteed stop mechanism, so fall back to the
        # first alternative that registers.
        try:
            if session_mode:
                hotkey = _register_hotkey_with_fallback(
                    sm, settings_store, settings.hotkey
                )
                hotkey_ok = hotkey is not None
                if not hotkey_ok:
                    wizard.show_startup_error(
                        "No hotkey could be registered. "
                        "Open settings to choose another."
                    )
                results = wizard.session_self_check(hotkey_registered=hotkey_ok)
                wizard.show_self_check(results)
            else:
                try:
                    if wizard.is_first_run():
                        wizard.run_wizard()  # modal; skippable with a warning
                        # The wizard may have saved a new hotkey.
                        settings = settings_store.load()
                except Exception:
                    log.exception("Setup wizard failed")

                hotkey = _register_hotkey_with_fallback(
                    sm, settings_store, settings.hotkey
                )
                if hotkey is None:
                    wizard.show_hotkey_registration_error(
                        RuntimeError("No hotkey could be registered.")
                    )
                elif hotkey != settings.hotkey:
                    settings.hotkey = hotkey
                    message = config.MSG_HOTKEY_FALLBACK.format(hotkey=hotkey)
                    event_queue.put(
                        MessageEvent(message, slot="status", kind="info")
                    )
                    try:
                        feedback.speak(message)
                    except Exception:  # pragma: no cover - never crash
                        pass
        except Exception:
            log.exception("Startup sequence failed")
            event_queue.put(
                MessageEvent(config.MSG_INTERNAL_ERROR, slot="status", kind="error")
            )
            try:
                sm.error_flash("Startup error")
            except Exception:  # pragma: no cover - never crash
                pass

        try:
            hud.set_hotkey_label(
                settings.hotkey
                if sm.is_hotkey_registered()
                else "unavailable — open settings"
            )
        except Exception:
            log.exception("Could not update the hotkey label")

        try:
            loop.start()
            loop_started = True
        except Exception:
            log.exception("Could not start the listening loop")
            event_queue.put(
                MessageEvent(config.MSG_INTERNAL_ERROR, slot="status", kind="error")
            )

    # 11. Show the HUD and run the tkinter main loop on the main thread.
    hud.show()
    hud.root.after(50, _startup)
    hud.run()

    log.info("JARVIS shut down cleanly.")


if __name__ == "__main__":
    main()
