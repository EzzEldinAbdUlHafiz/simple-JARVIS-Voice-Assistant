"""First-run calibration wizard and settings.

Five steps, each showing pass or fail:
1. API key — paste Gemini key, send a tiny test request, save with keyring.
2. Microphone check — user says a sentence, recognised text shown.
3. Noise calibration — one to two seconds of silence, store threshold.
4. Hotkey test — press the hotkey; offer alternatives on failure.
5. Voice test — Jarvis speaks one line; user confirms.

Detects first run by absence of a saved key and calibration file.
A session mode flag skips the wizard and runs a quick self-check.
"""


class SetupWizard:
    """Guides the user through first-run calibration."""

    def __init__(self, hud) -> None:
        self.hud = hud

    def run_wizard(self) -> None:
        """Run the five-step first-run wizard."""
        raise NotImplementedError("Setup wizard is not implemented yet.")

    def is_first_run(self) -> bool:
        """Return True if no saved key or calibration file exists."""
        raise NotImplementedError("First-run detection is not implemented yet.")

    def session_self_check(self) -> dict[str, bool]:
        """Run a quick self-check: key works, mic works, hotkey registered."""
        raise NotImplementedError("Session self-check is not implemented yet.")
