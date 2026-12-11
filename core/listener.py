"""Input interface, microphone source, and the background listening loop.

Defines a ``get_command`` interface so a webcam/gesture source can plug in
later without touching the rest of the pipeline.

The listening loop runs in a daemon thread, reads the state machine, and
publishes recognition results as :class:`RecognitionEvent` objects on the
shared event queue.
"""

import json
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import speech_recognition as sr

import config
from core.logger import Logger
from core.state_machine import State, StateMachine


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

    def get_command(self) -> CommandResult:
        """Capture one phrase from the mic and transcribe it.

        Returns a typed :class:`CommandResult`. Never raises raw
        exceptions — every failure mode becomes a typed result kind.
        """
        sr_recognizer = self._sr_recognizer()

        # --- Capture audio (blocking, up to ~15 s total) ---
        try:
            with self._mic as source:
                audio = sr_recognizer.listen(
                    source,
                    timeout=config.LISTEN_TIMEOUT,
                    phrase_time_limit=config.PHRASE_TIME_LIMIT,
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
    ) -> None:
        import queue

        self._sm = state_machine
        self._mic = microphone_source
        self._queue = event_queue
        self._logger = logger
        self._feedback = feedback
        self._handler = handler
        self._llm_processor = llm_processor
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._mic_error_reported = False  # Track MIC_ERROR state for publish-on-change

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

        Known limitation: ``Microphone.listen()`` is blocking, so a sleep
        press during capture does not take effect until capture ends (at
        most about 10 to 15 s). When it does, the wake id has changed and
        the result is discarded silently; the mic is released right away.
        Step 12 may refine this.
        """
        while not self._stop.is_set():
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
                continue

            # Only LISTENING drives the capture cycle.
            if state != State.LISTENING:
                time.sleep(0.1)
                continue

            # Atomically move LISTENING -> PROCESSING. If the hotkey moved
            # us elsewhere first, skip this cycle.
            if not self._sm.transition_if(State.LISTENING, State.PROCESSING):
                continue

            wake_id_before = self._sm.get_wake_id()

            # Capture + transcribe (blocking, up to ~15 s).
            result = self._mic.get_command()

            # Race rule: if the hotkey slept the app during capture, the
            # wake id changed. Discard the result silently.
            if self._sm.get_wake_id() != wake_id_before:
                continue

            # Race rule: if the state is no longer PROCESSING (hotkey
            # moved it to SLEEPING), discard the result.
            if self._sm.get_state() != State.PROCESSING:
                continue

            # Handle the result: publishes the RecognitionEvent, returns the
            # speakable line (subject to cooldown) or None.
            line = self._handle_result(result)

            if line is not None:
                # Something to speak: CAS to SPEAKING, then speak. If the CAS
                # fails (the user slept Jarvis mid-capture), do not speak at
                # all.
                if self._sm.transition_if(State.PROCESSING, State.SPEAKING):
                    self._handler.commit(result.kind)
                    self._feedback.speak(line)
                # on_speech_finished (wired in __init__) handles the tail
                # delay then returns SPEAKING -> LISTENING on the worker
                # thread.
            else:
                # Nothing to speak: return to LISTENING straight away.
                self._sm.transition_if(State.PROCESSING, State.LISTENING)

            # MIC_ERROR: back off 2 seconds so a dead mic doesn't hot-loop.
            if result.kind == ResultKind.MIC_ERROR:
                time.sleep(2.0)

    def _handle_result(self, result: CommandResult):
        """Publish and log a recognition result.

        MIC_ERROR is published only on transition into the error state
        (publish-on-state-change) to avoid queue spam while the mic is
        dead. A successful result after MIC_ERROR clears the flag.

        Returns the speakable line (subject to cooldown) or ``None`` if
        nothing should be spoken.
        """
        if result.kind == ResultKind.MIC_ERROR:
            if not self._mic_error_reported:
                self._mic_error_reported = True
                self._publish_result(result)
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
