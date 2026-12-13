"""Headless smoke test for the setup wizard / settings windows.

Builds both windows with fakes (hidden, no interaction), walks every
wizard page, builds every settings tab, then destroys everything. Catches
widget/layout/attribute errors without opening anything on screen.

Run from the project root:

    python tests/wizard_smoke.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import customtkinter as ctk

from core.listener import CommandResult, ResultKind
from core.state_machine import State
from core.settings import SettingsStore
from ui.setup_wizard import SetupWizard, WizardWindow


class _FakeMic:
    def get_command(self, listen_timeout=None, phrase_time_limit=None):
        return CommandResult(kind=ResultKind.SPEECH, text="hello world")

    def calibrate_noise(self, duration: float = 1.5) -> int:
        return 320

    def _sr_recognizer(self):
        class _R:
            energy_threshold = 320

        return _R()


class _FakeFeedback:
    def speak(self, text):
        pass

    def cancel(self):
        pass


class _FakeStateMachine:
    def get_state(self):
        return State.SLEEPING

    def is_hotkey_registered(self):
        return False

    def transition(self, state, message=""):
        pass

    def reregister_hotkey(self, hotkey):
        pass


class _FakeHud:
    def __init__(self, root):
        self.root = root

    def set_hotkey_label(self, hotkey):
        pass


def main() -> int:
    root = ctk.CTk()
    root.withdraw()

    tmp_dir = tempfile.mkdtemp(prefix="wizard_smoke_")
    wizard = SetupWizard(
        _FakeHud(root),
        mic=_FakeMic(),
        feedback=_FakeFeedback(),
        state_machine=_FakeStateMachine(),
        settings_store=SettingsStore(Path(tmp_dir) / "settings.json"),
        key_tester=lambda key: (True, "API key works."),
    )

    # --- Wizard: walk every page. ---
    win = WizardWindow(wizard, mode="wizard")
    win.withdraw()
    for index in range(len(win._pages)):
        win._show_page(index)
        root.update()
    assert len(win._pages) == 6, f"expected 6 pages, got {len(win._pages)}"
    assert win._results["key"] is None
    win.destroy()
    root.update()
    print(f"wizard pages OK ({len(win._pages)} pages)")

    # --- Settings: build every tab. ---
    win2 = WizardWindow(wizard, mode="settings")
    win2.withdraw()
    root.update()
    win2.destroy()
    root.update()
    print("settings tabs OK")

    root.destroy()
    print("Wizard smoke test passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
