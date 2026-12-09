"""Text-to-speech and audio cues.

Runs pyttsx3 on its own worker thread with a queue so speaking never
blocks the listening loop. Plays wake, sleep and error audio cues.
"""

import queue
import threading

import pyttsx3


class Feedback:
    """Speaks text and plays audio cues on a background worker thread."""

    def __init__(self) -> None:
        self._engine = pyttsx3.init()
        self._queue: queue.Queue[str] = queue.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def say(self, text: str) -> None:
        """Queue text to be spoken."""
        self._queue.put(text)

    def play_wake_cue(self) -> None:
        """Play the wake chime."""
        raise NotImplementedError("Wake cue is not implemented yet.")

    def play_sleep_cue(self) -> None:
        """Play the sleep tone."""
        raise NotImplementedError("Sleep cue is not implemented yet.")

    def play_error_cue(self) -> None:
        """Play the error tone."""
        raise NotImplementedError("Error cue is not implemented yet.")

    def _worker(self) -> None:
        """Drain the speech queue and speak each item."""
        while True:
            text = self._queue.get()
            if text is None:
                break
            self._engine.say(text)
            self._engine.runAndWait()

    def stop(self) -> None:
        """Stop the feedback worker."""
        self._queue.put(None)
        self._thread.join()
