"""Input interface, microphone source, and the background listening loop.

Defines a ``get_command`` interface so a webcam/gesture source can plug in
later without touching the rest of the pipeline.

The listening loop runs in a daemon thread, reads the state machine, and
publishes recognition results as :class:`RecognitionEvent` objects on the
shared event queue.
"""

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import speech_recognition as sr

import config
from core.logger import Logger
from core.state_machine import State, StateMachine, ConfirmClearedEvent
from core.tools.confirm import match_answer

log = logging.getLogger(__name__)


class ResultKind(Enum):
    """Typed outcome of a recognition attempt."""

    SPEECH = "speech"            # Transcribed text available
    SILENCE = "silence"          # Nothing heard (WaitTimeoutError)
    UNINTELLIGIBLE = "unintelligible"  # Speech detected, not understood
    SERVICE_FAILURE = "service_failure"  # Network/API error
    MIC_ERROR = "mic_error"      # Microphone unavailable or failing


@dataclass
class CommandResult:
    """Typed result of a command capture attempt."""

    kind: ResultKind
    text: str = ""               # Empty unless kind is SPEECH
    error_detail: str = ""       # Short human-readable detail, no stack traces
    latency_ms: int = 0          # Time spent in the recogniser (transcribe only)


@dataclass
class RecognitionEvent:
    """A recognition result published to the shared event queue.

    The queue carries both :class:`StateEvent` and :class:`RecognitionEvent`;
    consumers branch with ``isinstance``.
    """

    kind: ResultKind
    text: str = ""
    latency_ms: int = 0
    error_detail: str = ""
    timestamp: float = field(default_factory=time.monotonic)

@dataclass
class MessageEvent:
    """A HUD message event published to the shared event queue.

    The queue carries :class:`StateEvent`, :class:`RecognitionEvent` and
    :class:`MessageEvent`; consumers branch with ``isinstance``.

    Parameters
    ----------
    text:
        The message text to show.
    slot:
        Which HUD text line: ``"heard"`` (what was heard) or
        ``"status"`` (a status/feedback message).
    kind:
        ``"info"`` or ``"error"``, used for colouring.
    timestamp:
        Monotonic clock reading when the event was created.
    """

    text: str = ""
    slot: str = "status"
    kind: str = "info"
    timestamp: float = field(default_factory=time.monotonic)


class Listener:
    """Captures a phrase from an input source and returns a CommandResult."""

    def get_command(self) -> CommandResult:
        """Capture one phrase and return a typed result."""
        raise NotImplementedError("Listener.get_command is not implemented yet.")


class MicrophoneSource(Listener):
    """Microphone-backed implementation of the Listener interface.

    Captures audio from the microphone and delegates transcription to a
    swappable :class:`Recognizer`. Handles calibration, threshold clamping,
    and mic-error recovery.
    """

    def __init__(
        self,
        recognizer,
        calibration_path: Path = config.CALIBRATION_PATH,
    ) -> None:
        self._recognizer = recognizer
        self._calibration_path = calibration_path
        self._mic = sr.Microphone()
        self._calibrated = False
        self._mic_error_reported = False
        # Set by capture_audio() when the failure was the microphone itself
        # (not just silence), so callers can tell the two apart.
        self.last_capture_error = ""

        # Configure the underlying SpeechRecognition Recognizer.
        sr_recognizer = self._sr_recognizer()
        sr_recognizer.pause_threshold = config.PAUSE_THRESHOLD
        sr_recognizer.dynamic_energy_threshold = False

        # Load saved calibration if available.
        saved = self._load_calibration()
        if saved is not None:
            sr_recognizer.energy_threshold = saved
            self._calibrated = True

    # ------------------------------------------------------------------
    # Underlying recogniser access
    # ------------------------------------------------------------------

    def _sr_recognizer(self) -> sr.Recognizer:
        """Return the underlying speech_recognition.Recognizer."""
        return getattr(self._recognizer, "_sr_recognizer", None) or self._recognizer

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------

    def calibrate_noise(self, duration: float = 1.5) -> float:
        """Calibrate the energy threshold from ambient noise.

        Listens for ``duration`` seconds, calls
        ``adjust_for_ambient_noise``, clamps the result to a sane range,
        disables dynamic threshold adjustment, and persists the value.
        """
        sr_recognizer = self._sr_recognizer()
        with self._mic as source:
            sr_recognizer.adjust_for_ambient_noise(source, duration=duration)

        threshold = sr_recognizer.energy_threshold
        threshold = self._clamp_threshold(threshold)
        sr_recognizer.energy_threshold = threshold
        sr_recognizer.dynamic_energy_threshold = False
        self._calibrated = True
        self._save_calibration(threshold)
        return threshold

    def _clamp_threshold(self, value: float) -> int:
        """Sanity-clamp the energy threshold so a bad calibration can't
        deafen the mic."""
        return max(config.MIC_ENERGY_MIN, min(config.MIC_ENERGY_MAX, int(value)))

    def _save_calibration(self, threshold: int) -> None:
        """Persist the calibrated threshold to disk. Never raises."""
        try:
            self._calibration_path.parent.mkdir(parents=True, exist_ok=True)
            self._calibration_path.write_text(
                json.dumps({"energy_threshold": threshold}), encoding="utf-8"
            )
        except Exception:
            pass  # Calibration persistence is best-effort.

    def _load_calibration(self) -> int | None:
        """Load a previously saved threshold. Returns None if missing or
        corrupt. Clamps the loaded value to a sane range."""
        try:
            data = json.loads(self._calibration_path.read_text(encoding="utf-8"))
            raw = data.get("energy_threshold")
            if raw is None:
                return None
            return self._clamp_threshold(int(raw))
        except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None

    # ------------------------------------------------------------------
    # Listener interface
    # ------------------------------------------------------------------

    def get_command(
        self,
        listen_timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ) -> CommandResult:
        """Capture one phrase from the mic and transcribe it.

        Parameters
        ----------
        listen_timeout:
            Seconds to wait for a phrase to start (defaults to config).
        phrase_time_limit:
            Maximum phrase length in seconds (defaults to config).

        Returns a typed :class:`CommandResult`. Never raises raw
        exceptions — every failure mode becomes a typed result kind.
        """
        sr_recognizer = self._sr_recognizer()
        listen_timeout = (
            listen_timeout if listen_timeout is not None else config.LISTEN_TIMEOUT
        )
        phrase_time_limit = (
            phrase_time_limit
            if phrase_time_limit is not None
            else config.PHRASE_TIME_LIMIT
        )

        # --- Capture audio (blocking, up to ~15 s total) ---
        try:
            with self._mic as source:
                audio = sr_recognizer.listen(
                    source,
                    timeout=listen_timeout,
                    phrase_time_limit=phrase_time_limit,
                )
        except sr.WaitTimeoutError:
            # No phrase started within the listen timeout -> silence.
            return CommandResult(
                kind=ResultKind.SILENCE,
                text="",
                error_detail="No speech detected within timeout.",
                latency_ms=0,
            )
        except OSError as exc:
            return CommandResult(
                kind=ResultKind.MIC_ERROR,
                text="",
                error_detail=f"Microphone error: {exc}",
                latency_ms=0,
            )
        except AttributeError as exc:
            # Known PyAudio failure when no input device exists.
            return CommandResult(
                kind=ResultKind.MIC_ERROR,
                text="",
                error_detail=f"No microphone device: {exc}",
                latency_ms=0,
            )
        except Exception as exc:  # pragma: no cover - defensive
            return CommandResult(
                kind=ResultKind.MIC_ERROR,
                text="",
                error_detail=f"Unexpected capture error: {exc}",
                latency_ms=0,
            )

        # --- Transcribe (latency measured here only) ---
        return self._recognizer.transcribe(audio)

    def capture_audio(
        self,
        listen_timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ) -> sr.AudioData | None:
        """Capture one phrase as raw audio data, without transcribing it.

        Used by the voice-note tool: the recording ends on a pause (or
        at the phrase/time limit), and the raw PCM is encoded to MP3 by
        the caller. Uses the same saved calibration and thresholds as
        normal command capture.

        Returns ``None`` if nothing was heard or the microphone failed;
        the failure is logged, never raised. When the microphone itself
        failed, ``last_capture_error`` is set so callers can report it.
        """
        sr_recognizer = self._sr_recognizer()
        self.last_capture_error = ""
        listen_timeout = (
            listen_timeout if listen_timeout is not None else config.LISTEN_TIMEOUT
        )
        phrase_time_limit = (
            phrase_time_limit
            if phrase_time_limit is not None
            else config.PHRASE_TIME_LIMIT
        )
        try:
            with self._mic as source:
                return sr_recognizer.listen(
                    source,
                    timeout=listen_timeout,
                    phrase_time_limit=phrase_time_limit,
                )
        except sr.WaitTimeoutError:
            # True silence: not an error.
            return None
        except Exception as exc:
            self.last_capture_error = f"Microphone error: {exc}"
            log.warning("Audio capture failed: %s", exc)
            return None

    def capture_confirmation(
        self,
        listen_timeout: float = 8.0,
        phrase_time_limit: float = 10.0,
    ) -> CommandResult:
        """Capture a confirmation phrase with a lower sensitivity threshold.

        Short words like "yes" and "no" are quieter than normal speech, so
        the calibrated energy threshold may be too high to detect them.
        This method temporarily lowers the threshold so confirmation answers
        are reliably picked up, then restores the original threshold.

        Parameters
        ----------
        listen_timeout:
            Seconds to wait for a phrase to start.
        phrase_time_limit:
            Maximum phrase length in seconds.

        Returns a typed :class:`CommandResult`. Never raises raw exceptions.
        """
        sr_recognizer = self._sr_recognizer()
        original_threshold = sr_recognizer.energy_threshold
        # Lower threshold significantly for short confirmation words ("yes", "no").
        # Short words are quieter than normal speech, so we need higher sensitivity.
        sr_recognizer.energy_threshold = max(100, int(original_threshold * 0.3))

        try:
            return self.get_command(
                listen_timeout=listen_timeout,
                phrase_time_limit=phrase_time_limit,
            )
        finally:
            sr_recognizer.energy_threshold = original_threshold


class UnavailableMicrophoneSource(Listener):
    """Mic-less fallback used when PyAudio or the device cannot be opened.

    The app must still start when no microphone exists: the HUD, settings
    and hotkey keep working, and every capture attempt returns a typed
    MIC_ERROR so the user is told what is wrong instead of the app dying.
    """

    def __init__(self, reason: str = "Microphone unavailable.") -> None:
        self._reason = reason or "Microphone unavailable."
        self.last_capture_error = self._reason
        self._calibrated = True

    def get_command(
        self,
        listen_timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ) -> CommandResult:
        return CommandResult(
            kind=ResultKind.MIC_ERROR,
            text="",
            error_detail=self._reason,
        )

    def capture_audio(
        self,
        listen_timeout: float | None = None,
        phrase_time_limit: float | None = None,
    ):
        self.last_capture_error = self._reason
        return None

    def capture_confirmation(
        self,
        listen_timeout: float = 8.0,
        phrase_time_limit: float = 10.0,
    ) -> CommandResult:
        return CommandResult(
            kind=ResultKind.MIC_ERROR,
            text="",
            error_detail=self._reason,
        )

    def calibrate_noise(self, duration: float = 1.5) -> float:
        raise RuntimeError(self._reason)


class ListeningLoop:
    """Background loop that drives the listen -> transcribe -> publish cycle.

    Reads the state machine, captures audio only while LISTENING, and
    publishes :class:`RecognitionEvent` objects on the shared queue. The
    loop blocks on a wake event while SLEEPING (zero CPU) and exits
    cleanly on shutdown.
    """

    def __init__(
        self,
        state_machine: StateMachine,
        microphone_source: MicrophoneSource,
        event_queue: "queue.Queue",
        logger: Logger | None = None,
        feedback=None,
        handler=None,
        llm_processor=None,
        answer_queue=None,
    ) -> None:
        import queue

        self._sm = state_machine
        self._mic = microphone_source
        self._queue = event_queue
        self._logger = logger
        self._feedback = feedback
        self._handler = handler
        self._llm_processor = llm_processor
        self._answer_queue = answer_queue
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._mic_error_reported = False  # Track MIC_ERROR state for publish-on-change
        self._last_error_spoken = float("-inf")  # Throttle spoken loop-crash notices

        # Unblock the wake event whenever the state machine enters LISTENING.
        state_machine.set_on_listening(self._wake.set)
        # When the speech queue drains, wait the tail delay on the worker
        # thread then return SPEAKING -> LISTENING (CAS; no-op if already
        # SLEEPING due to a hotkey press mid-speech).
        if self._feedback is not None:
            self._feedback.on_speech_finished = self._on_speech_finished

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the background listening thread."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Request shutdown and wait for the thread to exit."""
        self._stop.set()
        self._wake.set()  # Unblock if waiting on wake.
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def _run(self) -> None:
        """Main loop: wait for wake, capture, transcribe, publish, repeat.

        Each iteration is guarded: an unexpected exception is logged,
        reported to the HUD and survived instead of silently killing the
        only capture thread.

        Known limitation: ``Microphone.listen()`` is blocking, so a sleep
        press during capture does not take effect until capture ends (at
        most about 10 to 15 s). When it does, the wake id has changed and
        the result is discarded silently; the mic is released right away.
        """
        while not self._stop.is_set():
            try:
                self._run_once()
            except Exception:
                self._handle_loop_error()

    def _handle_loop_error(self) -> None:
        """Report and recover from an unexpected listening-loop exception."""
        log.exception("Unexpected error in the listening loop")

        # Recover to LISTENING, but never wake a sleeping assistant.
        self._sm.transition_if(State.PROCESSING, State.LISTENING, "Recovered from error")
        self._sm.transition_if(State.SPEAKING, State.LISTENING, "Recovered from error")

        try:
            self._queue.put(
                MessageEvent(
                    text=config.MSG_INTERNAL_ERROR,
                    slot="status",
                    kind="error",
                )
            )
        except Exception:  # pragma: no cover - never crash
            pass

        feedback_available = (
            self._feedback is not None
            and getattr(self._feedback, "available", True)
        )
        if feedback_available:
            now = time.monotonic()
            if now - self._last_error_spoken >= config.CRASH_SPEAK_COOLDOWN:
                self._last_error_spoken = now
                try:
                    if self._sm.get_state() == State.LISTENING:
                        if self._sm.transition_if(State.LISTENING, State.SPEAKING):
                            self._feedback.speak(config.MSG_INTERNAL_ERROR)
                    elif self._sm.get_state() == State.SLEEPING:
                        # Mic is closed while sleeping, so a plain utterance
                        # cannot be transcribed.
                        self._feedback.speak(config.MSG_INTERNAL_ERROR)
                except Exception:  # pragma: no cover - never crash
                    pass

        time.sleep(config.LOOP_ERROR_BACKOFF)

    def _run_once(self) -> None:
        """Run one iteration of the listen -> transcribe -> publish cycle."""
        state = self._sm.get_state()

        # SLEEPING: block on wake event (zero CPU).
        if state == State.SLEEPING:
            self._wake.wait(timeout=0.1)
            self._wake.clear()
            # Hold off capture after wake so the wake cue isn't
            # transcribed. Only applies when we were woken from SLEEPING.
            if (
                self._sm.get_state() == State.LISTENING
                and self._feedback is not None
            ):
                time.sleep(self._feedback.cue_duration() + 0.1)
            return

        # Only LISTENING drives the capture cycle.
        if state != State.LISTENING:
            time.sleep(0.1)
            return

        # If a confirmation is pending, capture a voice yes/no answer
        # instead of a normal command. This keeps the loop running (no
        # freeze) while waiting for the user's answer.
        confirmation = self._sm.get_confirmation()
        if confirmation is not None:
            self._handle_confirmation_capture()
            return

        # Atomically move LISTENING -> PROCESSING. If the hotkey moved
        # us elsewhere first, skip this cycle.
        if not self._sm.transition_if(State.LISTENING, State.PROCESSING):
            return

        wake_id_before = self._sm.get_wake_id()

        # Capture + transcribe (blocking, up to ~15 s).
        result = self._mic.get_command()

        # Race rule: if the hotkey slept the app during capture, the
        # wake id changed. Discard the result silently.
        if self._sm.get_wake_id() != wake_id_before:
            return

        # Race rule: if the state is no longer PROCESSING (hotkey
        # moved it to SLEEPING), discard the result.
        if self._sm.get_state() != State.PROCESSING:
            return

        # Handle the result: publishes the RecognitionEvent, returns the
        # speakable line (subject to cooldown) or None.
        line = self._handle_result(result)

        # Empty or whitespace-only speech must not enter SPEAKING: the
        # feedback worker would return immediately and never fire
        # on_speech_finished, leaving the assistant stuck.
        if isinstance(line, str) and not line.strip():
            line = None

        if line is not None:
            # Mirror the final line (tool result, answer or error) on the
            # HUD so the user sees what was spoken.
            self._publish_status_line(line)

        feedback_available = (
            self._feedback is not None
            and getattr(self._feedback, "available", True)
        )

        if line is not None and feedback_available:
            # Something to speak: CAS to SPEAKING, then speak. If the CAS
            # fails (the user slept Jarvis mid-capture), do not speak.
            if self._sm.transition_if(State.PROCESSING, State.SPEAKING):
                if self._handler is not None:
                    try:
                        self._handler.commit(result.kind)
                    except Exception:  # pragma: no cover - never crash
                        log.warning("Result handler commit failed", exc_info=True)
                try:
                    self._feedback.speak(line)
                except Exception:  # pragma: no cover - never crash
                    log.warning("Failed to speak the result", exc_info=True)
                    self._sm.transition_if(State.SPEAKING, State.LISTENING)
            # on_speech_finished (wired in __init__) handles the tail
            # delay then returns SPEAKING -> LISTENING on the worker thread.
        else:
            # Nothing to speak (or no voice output): return to LISTENING.
            self._sm.transition_if(State.PROCESSING, State.LISTENING)

        # MIC_ERROR: back off so a dead mic doesn't hot-loop.
        if result.kind == ResultKind.MIC_ERROR:
            time.sleep(config.MIC_ERROR_BACKOFF)

    @staticmethod
    def _status_kind(text: str) -> str:
        """Classify a final spoken line for HUD colouring."""
        lowered = text.strip().lower()
        error_prefixes = (
            "error",
            "refused",
            "cancelled",
            "i can't",
            "i couldn't",
            "i could not",
            "i've reached",
            "my api key",
            "i need an api key",
            "something went wrong",
        )
        return "error" if lowered.startswith(error_prefixes) else "info"

    def _publish_status_line(self, text: str) -> None:
        """Publish the final spoken line on the HUD status line."""
        try:
            self._queue.put(
                MessageEvent(
                    text=text,
                    slot="status",
                    kind=self._status_kind(text),
                )
            )
        except Exception:  # pragma: no cover - never crash
            pass

    def _handle_confirmation_capture(self) -> None:
        """Capture a voice or HUD-button yes/no answer for a confirmation.

        Keeps listening until the user answers, presses a button, says no,
        or the state-machine timer expires. Silence does NOT count as an
        answer. The hotkey can sleep Jarvis at any point: then the
        confirmation is cleared, the pending plan is cancelled, and
        nothing executes.

        Every failure (microphone, service, unexpected) aborts safely.
        The timeout speaks a clear line instead of resolving silently.
        This method never raises.
        """
        confirmation = self._sm.get_confirmation()
        if confirmation is None:
            return
        resolve_event = confirmation["resolve_event"]

        # Tell the user Jarvis is listening for their voice answer.
        self._publish_status_line("Listening for yes or no...")

        if self._feedback is not None:
            try:
                self._feedback.play_wake_cue()
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to play confirmation listening cue", exc_info=True)

        # Give the wake cue a moment to finish so its audio isn't picked up
        # by the microphone when we start listening.
        time.sleep(1.0)

        answer: str | None = None
        service_failures = 0

        try:
            while answer is None and not resolve_event.is_set():
                if self._stop.is_set():
                    return

                state = self._sm.get_state()
                if state == State.SLEEPING:
                    # Hotkey slept Jarvis: cancel everything, execute nothing.
                    self._sm.clear_confirmation()
                    self._publish_confirmation_cleared()
                    self._cancel_pending_plan()
                    return
                if state != State.LISTENING:
                    # ERROR flash or another transient state: wait briefly.
                    time.sleep(0.1)
                    continue

                # HUD buttons first so a click is not delayed by a capture.
                button_answer = self._read_button_answer()
                if button_answer is not None:
                    answer = button_answer
                    break

                result = self._mic.capture_confirmation(
                    listen_timeout=4.0, phrase_time_limit=6.0
                )

                if result.kind == ResultKind.SPEECH:
                    log.info("Confirmation capture heard: %s", result.text)
                    matched = match_answer(result.text)
                    if matched in ("yes", "no"):
                        answer = matched
                    # Unclear speech -> keep listening.
                elif result.kind == ResultKind.SILENCE:
                    pass
                elif result.kind == ResultKind.MIC_ERROR:
                    self._abort_confirmation(config.MSG_MIC_ERROR)
                    return
                elif result.kind == ResultKind.SERVICE_FAILURE:
                    service_failures += 1
                    if service_failures >= 2:
                        self._abort_confirmation(config.MSG_SERVICE_FAILURE)
                        return
                # UNINTELLIGIBLE -> keep listening.

                # A button answer may have arrived while the capture blocked.
                if answer is None:
                    button_answer = self._read_button_answer()
                    if button_answer is not None:
                        answer = button_answer
                        break
        except Exception:
            log.exception("Confirmation capture failed")
            self._abort_confirmation(config.MSG_INTERNAL_ERROR)
            return

        line: str | None = None
        if answer is None:
            # The state-machine timer resolved the confirmation as "no"
            # without a voice or button answer: this is a timeout.
            self._cancel_pending_plan()
            line = config.MSG_CONFIRM_TIMEOUT
        elif self._llm_processor is not None:
            try:
                line = self._llm_processor.continue_after_confirmation(answer)
            except Exception:  # pragma: no cover - never crash
                log.exception("Failed to continue after confirmation")
                line = config.MSG_TOOL_FAILED

        # Hide the HUD confirmation panel.
        self._publish_confirmation_cleared()

        if isinstance(line, str) and line.strip():
            self._publish_status_line(line)
            feedback_available = (
                self._feedback is not None
                and getattr(self._feedback, "available", True)
            )
            if feedback_available and self._sm.transition_if(
                State.LISTENING, State.SPEAKING
            ):
                try:
                    self._feedback.speak(line)
                except Exception:  # pragma: no cover - never crash
                    log.warning("Failed to speak confirmation result", exc_info=True)
                    self._sm.transition_if(State.SPEAKING, State.LISTENING)
        # If line is None, stay in LISTENING.

    def _read_button_answer(self) -> str | None:
        """Return "yes"/"no" from the HUD answer queue, or None if empty."""
        if self._answer_queue is None:
            return None
        try:
            value = self._answer_queue.get_nowait()
        except Exception:  # queue.Empty (and anything else)
            return None
        if value == "yes":
            return "yes"
        if value in ("no", "cancelled"):
            return "no"
        return None

    def _publish_confirmation_cleared(self) -> None:
        """Hide the HUD confirmation panel. Never raises."""
        try:
            self._queue.put(ConfirmClearedEvent())
        except Exception:  # pragma: no cover - never crash
            pass

    def _cancel_pending_plan(self) -> None:
        """Drop the plan awaiting confirmation. Never raises."""
        cancel = getattr(self._llm_processor, "cancel_pending", None)
        if callable(cancel):
            try:
                cancel()
            except Exception:  # pragma: no cover - defensive
                log.warning("Failed to cancel the pending plan", exc_info=True)

    def _abort_confirmation(self, message: str) -> None:
        """Clear a confirmation without executing, hide and speak a line."""
        try:
            self._sm.clear_confirmation()
        except Exception:  # pragma: no cover - defensive
            pass
        self._publish_confirmation_cleared()
        self._cancel_pending_plan()
        self._publish_status_line(message)

        feedback_available = (
            self._feedback is not None
            and getattr(self._feedback, "available", True)
        )
        if feedback_available and self._sm.transition_if(
            State.LISTENING, State.SPEAKING
        ):
            try:
                self._feedback.speak(message)
            except Exception:  # pragma: no cover - never crash
                log.warning("Failed to speak confirmation abort", exc_info=True)
                self._sm.transition_if(State.SPEAKING, State.LISTENING)

    def _handle_result(self, result: CommandResult):
        """Publish and log a recognition result.

        MIC_ERROR is published only on transition into the error state
        (publish-on-state-change) to avoid queue spam while the mic is
        dead. A successful result after MIC_ERROR clears the flag.

        Returns the speakable line (subject to cooldown) or ``None`` if
        nothing should be spoken.
        """
        if result.kind == ResultKind.MIC_ERROR:
            first = not self._mic_error_reported
            self._mic_error_reported = True
            if first:
                self._publish_result(result)
                # Route the first failure through the result handler so the
                # microphone message is spoken (subject to its cooldown) and
                # shown on the HUD. Retries stay silent to avoid spam.
                if self._handler is not None:
                    try:
                        return self._handler.handle(result)
                    except Exception:  # pragma: no cover - defensive
                        log.warning(
                            "Result handler failed on MIC_ERROR", exc_info=True
                        )
            return None

        # Mic recovered (or was never in error): clear the flag.
        if self._mic_error_reported:
            self._mic_error_reported = False

        # Publish the recognition result on the shared queue.
        self._publish_result(result)

        # For SPEECH results, route through the LLM processor (which
        # handles logging, validation, and returns the line to speak).
        # Non-speech results are handled by the result handler (spoken
        # status lines + HUD messages) and logged here with empty LLM
        # fields.
        if result.kind == ResultKind.SPEECH and self._llm_processor is not None:
            return self._llm_processor.process(result.text)

        # Log through the optional logger (never breaks the loop).
        if self._logger is not None:
            try:
                self._logger.log(
                    recognized_text=result.text,
                    raw_model_output="",
                    parsed_steps=[],
                    risk_tier="",
                    outcome=result.kind.value,
                    latency_ms=result.latency_ms,
                )
            except Exception:
                pass

        # Let the result handler decide what to speak and what HUD message
        # to publish.
        if self._handler is not None:
            return self._handler.handle(result)
        return None

    def _on_speech_finished(self) -> None:
        """Wait the tail delay on the worker thread, then return to LISTENING.

        Runs on the feedback worker thread (fired by on_speech_finished),
        so it cannot delay a queued utterance. The CAS is a no-op if the
        state became SLEEPING mid-speech.
        """
        time.sleep(config.SPEAKING_TAIL_DELAY)
        self._sm.transition_if(State.SPEAKING, State.LISTENING)

    def _publish_result(self, result: CommandResult) -> None:
        """Publish a recognition result as a RecognitionEvent on the queue."""
        event = RecognitionEvent(
            kind=result.kind,
            text=result.text,
            latency_ms=result.latency_ms,
            error_detail=result.error_detail,
        )
        try:
            self._queue.put(event)
        except Exception:
            pass  # Queue should never block, but stay safe.

    # ------------------------------------------------------------------
    # Voice confirmation capture
    # ------------------------------------------------------------------

    def capture_voice_confirmation(self) -> str | None:
        """Capture one short phrase for confirmation yes/no matching.

        Used during the confirmation flow so the user can answer "yes" or
        "no" by voice instead of only clicking HUD buttons. Uses generous
        timeouts and a lower energy threshold so short words like "yes" and
        "no" are reliably detected.
        Returns the recognised text, or None if nothing usable was heard.
        """
        result = self._mic.capture_confirmation(listen_timeout=8.0, phrase_time_limit=10.0)
        if result.kind == ResultKind.SPEECH:
            return result.text
        return None
