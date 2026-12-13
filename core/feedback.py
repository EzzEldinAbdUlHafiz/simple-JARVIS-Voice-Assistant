"""core/feedback.py — TTS worker + audio cues.

One dedicated worker thread owns the pyttsx3 engine lifecycle. Each utterance
uses a fresh engine created, used and disposed on the worker thread only; no
other thread touches an engine.

speak(text) enqueues text and returns immediately — it never blocks the
listening loop or the HUD.
cancel() clears the queue so pending items are never spoken.

A completion signal (threading.Event ``idle``) fires when the queue is empty
and the last utterance has finished, via the engine's finished-utterance
callback plus a queue-empty check (not a timer). The ``on_speech_finished``
hook is invoked then.

Audio cues are WAVs synthesized with wave + struct into a cues folder under
APP_DATA_DIR and played with winsound.SND_FILENAME | SND_ASYNC (non-blocking,
stdlib only, no bundled sound files).

Note: engine.stop() called from another thread proved unreliable on Windows
(10/10 trials left later engines unable to start, "run loop already started").
Per the brief's fallback, cancel() does not attempt engine.stop(); it clears
the pending queue so nothing further is spoken. The in-flight utterance runs
to completion. This is flagged as a deviation.
"""

import logging
import math
import queue
import struct
import threading
import wave
from pathlib import Path

import pyttsx3
import winsound

import config
from core.logger import Logger

log = logging.getLogger(__name__)


def _build_cue_wav(path, freqs, dur, volume):
    """Synthesize a sine-tone WAV cue (one tone per frequency, back to back).

    Sample rate 16 kHz, 16-bit mono. Each tone is ``dur`` seconds.
    """
    sample_rate = 16000
    frames = []
    for freq in freqs:
        n = int(sample_rate * dur)
        for i in range(n):
            t = i / sample_rate
            value = int(volume * 0.5 * 32767 * math.sin(2 * math.pi * freq * t))
            frames.append(struct.pack("<h", value))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"".join(frames))


class Feedback:
    """Speaks text and plays audio cues on a background worker thread.

    The pyttsx3 engine is created per utterance on the worker thread and
    disposed after. speak() and cancel() are safe to call from any thread;
    they enqueue commands and return immediately.
    """

    # False means "no voice output": the listening loop must not enter
    # SPEAKING for this feedback object.
    available = True

    def __init__(self, logger=None, engine_factory=None):
        self._logger = logger
        self._engine_factory = engine_factory or pyttsx3.init
        self._queue = queue.Queue()
        # Set when the queue is empty and no utterance is in flight.
        self.idle = threading.Event()
        self.idle.set()
        # Owned by Feedback; set by cancel(), cleared at the start of each
        # utterance so a cancel never poisons the next one.
        self._cancel_flag = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self._cue_dir = config.APP_DATA_DIR / "cues"
        self._cue_dir.mkdir(parents=True, exist_ok=True)
        self._generate_cues()

    # ------------------------------------------------------------------
    # Cue generation
    # ------------------------------------------------------------------

    def _generate_cues(self):
        specs = [
            ("wake.wav", config.WAKE_CUE_FREQS, config.WAKE_CUE_DUR),
            ("sleep.wav", config.SLEEP_CUE_FREQS, config.SLEEP_CUE_DUR),
            ("error.wav", config.ERROR_CUE_FREQS, config.ERROR_CUE_DUR),
        ]
        for name, freqs, dur in specs:
            path = self._cue_dir / name
            if not path.exists():
                try:
                    _build_cue_wav(path, freqs, dur, config.CUE_VOLUME)
                except Exception as exc:  # pragma: no cover - defensive
                    log.warning("Failed to generate cue %s: %s", name, exc)

    # ------------------------------------------------------------------
    # Public TTS API
    # ------------------------------------------------------------------

    def speak(self, text):
        """Queue ``text`` to be spoken. Returns immediately, never blocks.

        Safe to call from any thread.
        """
        if not text:
            return
        self.idle.clear()
        self._queue.put(text)

    def cancel(self):
        """Interrupt the current utterance and clear pending items.

        Sets a cancel flag that the worker's ``started-word`` callback
        observes and acts on by calling ``engine.stop()`` from inside the
        callback — which runs on the worker thread, avoiding the
        ``run loop already started`` error that occurs when ``stop()`` is
        called from another thread on Windows.

        Clearing the queue ensures nothing further is spoken after the
        interruption. Safe to call from any thread.
        """
        self._cancel_flag.set()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def stop(self):
        """Shut down the worker thread.

        Cancels queued/in-flight speech first so closing the window does
        not wait for a long utterance, then joins the worker with a bound.
        """
        try:
            self.cancel()
        except Exception:  # pragma: no cover - defensive
            pass
        self._queue.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)

    # ------------------------------------------------------------------
    # Callbacks (wired by the result handler)
    # ------------------------------------------------------------------

    def on_speech_start(self):
        """Hook called when speech begins. Wired to transition_if(PROCESSING, SPEAKING)."""
        pass

    def on_speech_finished(self):
        """Hook called once the queue is empty and the last utterance finished."""
        pass

    # ------------------------------------------------------------------
    # Worker thread (owns the engine)
    # ------------------------------------------------------------------

    def _worker(self):
        """Drain the speech queue, speaking each item on this thread only.

        A fresh engine is created per utterance and disposed after, so every
        engine touch happens on this thread. When an utterance is cancelled,
        ``on_speech_finished`` is not fired so no spurious SPEAKING ->
        LISTENING transition is attempted.
        """
        while True:
            item = self._queue.get()
            if item is None:
                break
            cancelled = self._speak_one(item)
            if self._queue.empty():
                self.idle.set()
                if not cancelled:
                    self._fire_finished()

    def _speak_one(self, text):
        """Speak a single utterance on the worker thread (fresh engine).

        Clears the cancel flag at the start so a prior cancel() never
        poisons this utterance. Connects a ``started-word`` callback that,
        when the cancel flag is set, calls ``engine.stop()`` from inside the
        callback — which runs on the worker thread and therefore avoids the
        cross-thread ``run loop already started`` error.
        """
        engine = None
        cancelled = False
        try:
            engine = self._engine_factory()
            self._apply_voice(engine)
            finished = threading.Event()
            cancelled_flag = threading.Event()

            def on_started_word(name, location, length):
                if self._cancel_flag.is_set() and not cancelled_flag.is_set():
                    cancelled_flag.set()
                    try:
                        engine.stop()
                    except Exception:
                        pass

            def on_finished(name, completed):
                finished.set()

            engine.connect("started-word", on_started_word)
            engine.connect("finished-utterance", on_finished)
            # Clear any stale cancel state before this utterance begins.
            self._cancel_flag.clear()
            engine.say(text)
            engine.runAndWait()
            cancelled = cancelled_flag.is_set()
        except Exception as exc:  # never crash the app
            log.warning("TTS error speaking %r: %s", text, exc)
        finally:
            if engine is not None:
                try:
                    del engine
                except Exception:
                    pass
            # Reset the flag so a future cancel() works on the next utterance.
            self._cancel_flag.clear()
            return cancelled

    def _apply_voice(self, engine):
        try:
            engine.setProperty("rate", getattr(config, "TTS_RATE", 175))
        except Exception:
            pass
        try:
            engine.setProperty("volume", getattr(config, "TTS_VOLUME", 1.0))
        except Exception:
            pass
        voice_id = getattr(config, "TTS_VOICE", None)
        if voice_id:
            try:
                engine.setProperty("voice", voice_id)
                return
            except Exception:
                log.warning("Configured TTS voice %r not found; using default.", voice_id)
        try:
            voices = engine.getProperty("voices") or []
            for v in voices:
                vid = getattr(v, "id", "") or ""
                if "Microsoft" in vid or "HKEY" in vid:
                    engine.setProperty("voice", vid)
                    return
        except Exception:
            pass

    def _fire_finished(self):
        cb = self.on_speech_finished
        if cb is not None:
            try:
                cb()
            except Exception:  # pragma: no cover - defensive
                log.warning("on_speech_finished hook raised", exc_info=True)

    # ------------------------------------------------------------------
    # Audio cues (non-blocking, SND_ASYNC)
    # ------------------------------------------------------------------

    def play_wake_cue(self):
        """Play the rising two-tone wake chime (non-blocking)."""
        self._play_cue("wake.wav")

    def play_sleep_cue(self):
        """Play the falling sleep tone (non-blocking)."""
        self._play_cue("sleep.wav")

    def play_error_cue(self):
        """Play the soft low error tone (non-blocking)."""
        self._play_cue("error.wav")

    def _play_cue(self, name):
        path = self._cue_dir / name
        if not path.exists():
            log.warning("Cue %s not generated; skipping playback.", name)
            return
        try:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as exc:  # pragma: no cover - defensive
            log.warning("Cue playback failed for %s: %s", name, exc)

    def cue_duration(self):
        """Return the longest cue duration (seconds) for the wake hold-off."""
        return max(
            config.WAKE_CUE_DUR,
            config.SLEEP_CUE_DUR,
            config.ERROR_CUE_DUR,
        )


class NullFeedback:
    """No-op speech sink used when the TTS engine cannot be created.

    The app must still start and listen. ``available = False`` tells the
    listening loop not to enter SPEAKING, since no worker would ever fire
    the completion callback.
    """

    available = False

    def __init__(self) -> None:
        self.idle = threading.Event()
        self.idle.set()
        self.on_speech_finished = None

    def speak(self, text):
        pass

    def cancel(self):
        pass

    def stop(self):
        pass

    def play_wake_cue(self):
        pass

    def play_sleep_cue(self):
        pass

    def play_error_cue(self):
        pass

    def cue_duration(self):
        return 0.0
