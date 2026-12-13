"""First-run calibration wizard and settings window.

Five wizard steps, each showing pass or fail:
1. API key — paste Gemini key, send a tiny test request, save with keyring.
2. Microphone check — user says a sentence, recognised text shown.
3. Noise calibration — one to two seconds of silence, store threshold.
4. Hotkey test — press the hotkey; offer alternatives on failure.
5. Voice test — Jarvis speaks one line; user confirms.

The same window doubles as the settings surface (gear icon) with tabs for
the API key, microphone recalibration, hotkey change and LLM provider.

Threading rules:

* All blocking work (Gemini test request, ``mic.get_command()``,
  ``calibrate_noise``, temporary hotkey wait) runs on a worker thread.
* Worker results return through a ``queue.Queue`` polled with ``after()``
  so no widget is ever touched from a worker thread.
* The window is modal (``transient`` + ``grab_set``) and topmost, because
  the HUD is always-on-top.

First-run detection: a saved key is missing **or** the calibration file is
missing. A session mode flag skips the wizard and runs a quick self-check
(key works, mic works, hotkey registered) instead.
"""

from __future__ import annotations

import logging
import queue
import threading
from tkinter import messagebox

import customtkinter as ctk
import keyboard

import config
from core import secrets
from core.llm.gemini import test_api_key
from core.listener import ResultKind
from core.settings import Settings, SettingsStore
from core.state_machine import State

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_WINDOW_W = 560
_WINDOW_H = 470

STEP_NAMES = ["API key", "Microphone", "Noise calibration", "Hotkey", "Voice"]

COLOR_PASS = "#10b981"   # green
COLOR_FAIL = "#ef4444"   # red
COLOR_INFO = "#9ca3af"   # dim grey

# Friendly failure lines for the microphone check (wizard + self-check).
_MIC_FAILURES = {
    ResultKind.SILENCE: "I didn't hear anything. Check the microphone and try again.",
    ResultKind.UNINTELLIGIBLE: "I heard something but couldn't understand it. Try again.",
    ResultKind.SERVICE_FAILURE: "I can't reach the speech service. Check your connection.",
    ResultKind.MIC_ERROR: "I can't access the microphone.",
}


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class SetupWizard:
    """Guides the user through first-run calibration and settings.

    Parameters
    ----------
    hud:
        The :class:`ui.hud.HUD` instance (parent window, footer updates).
    mic:
        The shared :class:`core.listener.MicrophoneSource`.
    feedback:
        The shared :class:`core.feedback.Feedback` (voice test, cancel).
    state_machine:
        The :class:`core.state_machine.StateMachine` (sleep before settings,
        hotkey re-registration, registration checks).
    settings_store:
        The :class:`core.settings.SettingsStore` (hotkey/provider).
    key_tester:
        Callable ``(api_key) -> (ok, message)``; defaults to
        :func:`core.llm.gemini.test_api_key`. Injectable for tests.
    apply_provider:
        Callable ``(provider_name) -> None`` that rebuilds the LLM
        provider live when the settings change it.
    """

    def __init__(
        self,
        hud,
        *,
        mic,
        feedback,
        state_machine,
        settings_store: SettingsStore,
        key_tester=test_api_key,
        apply_provider=None,
    ) -> None:
        self.hud = hud
        self.mic = mic
        self.feedback = feedback
        self.state_machine = state_machine
        self.settings_store = settings_store
        self.key_tester = key_tester
        self.apply_provider = apply_provider
        self._window: "WizardWindow | None" = None

    # ------------------------------------------------------------------
    # First-run detection
    # ------------------------------------------------------------------

    def is_first_run(self) -> bool:
        """Return True if no saved key or calibration file exists."""
        try:
            has_key = secrets.get_key() is not None
        except Exception:
            has_key = False
        try:
            has_calibration = config.CALIBRATION_PATH.exists()
        except Exception:
            has_calibration = False
        return not has_key or not has_calibration

    # ------------------------------------------------------------------
    # Wizard
    # ------------------------------------------------------------------

    def run_wizard(self) -> bool:
        """Run the five-step first-run wizard (blocks until closed).

        Returns True when the key and calibration both passed.
        """
        self._window = WizardWindow(self, mode="wizard")
        completed = self._window.run_modal()
        self._window = None
        return completed

    # ------------------------------------------------------------------
    # Settings (gear icon)
    # ------------------------------------------------------------------

    def open_settings(self) -> None:
        """Open the settings window (single instance, main thread only).

        Puts Jarvis to sleep first so the microphone is free for
        recalibration and the hotkey test does not fight the listening
        loop.
        """
        if self._window is not None:
            try:
                if self._window.winfo_exists():
                    self._window.lift()
                    self._window.focus_force()
                    return
            except Exception:
                pass

        try:
            if self.state_machine is not None and (
                self.state_machine.get_state() != State.SLEEPING
            ):
                self.state_machine.transition(State.SLEEPING, "Settings opened")
        except Exception:
            log.warning("Could not sleep Jarvis before opening settings", exc_info=True)

        self._window = WizardWindow(self, mode="settings")
        self._window.run_modal()
        self._window = None

    def close(self) -> None:
        """Close any open wizard/settings window (HUD close handler)."""
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
            self._window = None

    # ------------------------------------------------------------------
    # Settings persistence
    # ------------------------------------------------------------------

    def save_hotkey(self, hotkey: str) -> bool:
        """Persist a new hotkey, leaving the provider unchanged."""
        current = self.settings_store.load()
        settings = Settings(hotkey=hotkey, llm_provider=current.llm_provider)
        return self.settings_store.save(settings)

    # ------------------------------------------------------------------
    # Session mode self-check
    # ------------------------------------------------------------------

    def session_self_check(self, hotkey_registered: bool | None = None) -> dict:
        """Run the quick self-check: key works, mic works, hotkey registered.

        Parameters
        ----------
        hotkey_registered:
            Registration result supplied by ``main`` after it tried to
            register the hotkey. When None, the state machine is asked.

        Returns a dict ``{"key": {...}, "mic": {...}, "hotkey": {...}}``
        with ``{"ok": bool, "detail": str}`` per check.
        """
        results: dict = {}

        # Key check (one tiny request).
        try:
            ok, detail = self.key_tester(secrets.get_key() or "")
        except Exception as exc:  # never raise from a self-check
            log.exception("Self-check key test failed")
            ok, detail = False, f"Key test failed: {exc}"
        results["key"] = {"ok": ok, "detail": detail}

        # Microphone check (one capture).
        try:
            result = self.mic.get_command(
                listen_timeout=8.0, phrase_time_limit=8.0
            )
        except Exception as exc:
            log.exception("Self-check mic test failed")
            result = None
            detail = f"Microphone test failed: {exc}"
        if result is not None:
            if result.kind == ResultKind.SPEECH and result.text:
                detail = f'Heard: "{result.text}"'
            else:
                detail = _MIC_FAILURES.get(
                    result.kind, result.error_detail or result.kind.value
                )
            results["mic"] = {"ok": result.kind == ResultKind.SPEECH, "detail": detail}
        else:
            results["mic"] = {"ok": False, "detail": detail}

        # Hotkey check (registration state).
        if hotkey_registered is None and self.state_machine is not None:
            try:
                hotkey_registered = self.state_machine.is_hotkey_registered()
            except Exception:
                hotkey_registered = False
        results["hotkey"] = {
            "ok": bool(hotkey_registered),
            "detail": "registered." if hotkey_registered else "not registered.",
        }
        return results

    def show_self_check(self, results: dict) -> None:
        """Display the self-check results in a topmost dialog.

        Must be called on the main thread. Closing the dialog continues
        to the HUD regardless of failures (session mode decision).
        """
        rows = []
        for name in ("key", "mic", "hotkey"):
            entry = results.get(name) or {"ok": False, "detail": "not checked"}
            mark = "PASS" if entry.get("ok") else "FAIL"
            rows.append(f"{mark}   {name}: {entry.get('detail', '')}")
        text = "\n".join(rows)

        top = ctk.CTkToplevel(self.hud.root)
        top.title("JARVIS session self-check")
        top.attributes("-topmost", True)
        top.transient(self.hud.root)
        top.geometry("540x240")
        top.resizable(False, False)
        ctk.CTkLabel(
            top, text="Session self-check",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            top, text=text, justify="left", anchor="w",
            font=ctk.CTkFont(size=13),
        ).pack(anchor="w", padx=16, pady=(0, 8))
        ctk.CTkButton(top, text="OK", width=90, command=top.destroy).pack(pady=8)
        top.after(100, lambda: (top.lift(), top.focus_force()))

    def show_hotkey_registration_error(self, exc) -> None:
        """Show a warning dialog when the hotkey could not be registered."""
        try:
            messagebox.showwarning("Hotkey problem", str(exc), parent=self.hud.root)
        except Exception:
            log.warning("Could not show hotkey error dialog: %s", exc)

    def show_startup_error(self, message: str) -> None:
        """Show a non-fatal startup warning with the HUD as parent."""
        try:
            messagebox.showwarning(
                "JARVIS startup", message, parent=self.hud.root
            )
        except Exception:
            log.warning("Could not show startup warning: %s", message)


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------

class WizardWindow(ctk.CTkToplevel):
    """The setup wizard / settings window (main thread only).

    ``mode="wizard"`` shows the five sequential steps plus a summary.
    ``mode="settings"`` shows tabs for the key, microphone, hotkey and
    provider. Both share the same section builders and worker pattern.
    """

    def __init__(self, wizard: SetupWizard, mode: str = "wizard") -> None:
        super().__init__(wizard.hud.root)
        self._wizard = wizard
        self._mode = mode

        current = wizard.settings_store.load()

        # Outcomes per step: True (pass), False (fail) or None (skipped).
        self._results: dict = {
            "key": None,
            "mic": None,
            "calibration": None,
            "hotkey": None,
            "voice": None,
        }
        self._chosen_hotkey: str = current.hotkey
        self._page_index = 0
        self._pages: list = []
        self._worker_busy = False
        self._worker_results: "queue.Queue" = queue.Queue()

        self.title("JARVIS Setup" if mode == "wizard" else "JARVIS Settings")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_close_request)

        self._build_common()
        if mode == "wizard":
            self._build_wizard()
        else:
            self._build_settings()

        self.after(150, self._center_and_grab)

    # ------------------------------------------------------------------
    # Modal helpers
    # ------------------------------------------------------------------

    def run_modal(self) -> bool:
        """Show modally and block until the window is closed."""
        try:
            self.transient(self._wizard.hud.root)
            self.wait_window(self)
        except Exception:
            log.exception("Wizard modal loop failed")
        return self._wizard_completed()

    def _wizard_completed(self) -> bool:
        """True when the key and calibration both passed."""
        return self._results.get("key") is True and (
            self._results.get("calibration") is True
        )

    def _center_and_grab(self) -> None:
        """Center over the HUD and grab input (deferred until viewable)."""
        try:
            self.update_idletasks()
            parent = self.master
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            x = px + max(0, (pw - _WINDOW_W) // 2)
            y = py + max(0, (ph - _WINDOW_H) // 2)
            self.geometry(f"{_WINDOW_W}x{_WINDOW_H}+{x}+{y}")
        except Exception:
            self.geometry(f"{_WINDOW_W}x{_WINDOW_H}")
        try:
            self.grab_set()
            self.focus_force()
            self.lift()
        except Exception:
            pass  # grab can fail if the window is not viewable yet

    def _on_close_request(self) -> None:
        """Close: warn when the wizard is left incomplete."""
        if self._mode == "wizard" and not self._wizard_completed():
            proceed = messagebox.askyesno(
                "Skip setup?",
                "Setup is incomplete. Jarvis may not work fully until the "
                "API key and calibration are done. Continue anyway?",
                parent=self,
            )
            if not proceed:
                return
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    # ------------------------------------------------------------------
    # Worker pattern (blocking work off the main thread)
    # ------------------------------------------------------------------

    def _run_worker(self, fn, on_done) -> None:
        """Run ``fn`` on a worker thread; deliver (kind, detail) to on_done.

        ``kind`` is ``"ok"`` or ``"error"``; ``detail`` is the return
        value or the exception text. Only one worker runs at a time.
        """
        if self._worker_busy:
            return
        self._worker_busy = True

        def target():
            try:
                payload = fn()
                self._worker_results.put((on_done, "ok", payload))
            except Exception as exc:
                log.exception("Setup worker failed")
                self._worker_results.put((on_done, "error", str(exc)))

        threading.Thread(target=target, daemon=True).start()
        self.after(50, self._poll_worker)

    def _poll_worker(self) -> None:
        """Deliver one worker result to its callback (main thread)."""
        try:
            on_done, kind, detail = self._worker_results.get_nowait()
        except queue.Empty:
            if self._alive():
                self.after(50, self._poll_worker)
            return
        self._worker_busy = False
        if self._alive() and on_done is not None:
            try:
                on_done(kind, detail)
            except Exception:
                log.exception("Setup callback failed")

    def _alive(self) -> bool:
        try:
            return bool(self.winfo_exists())
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Shared chrome
    # ------------------------------------------------------------------

    def _build_common(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._header = ctk.CTkLabel(
            self, text="", font=ctk.CTkFont(size=16, weight="bold"), anchor="w"
        )
        self._header.grid(row=0, column=0, padx=16, pady=(14, 4), sticky="ew")

        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.grid(row=1, column=0, padx=16, pady=4, sticky="nsew")
        self._body.grid_rowconfigure(0, weight=1)
        self._body.grid_columnconfigure(0, weight=1)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, padx=16, pady=(4, 14), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        self._status = ctk.CTkLabel(
            footer, text="", text_color=COLOR_INFO, anchor="w", justify="left"
        )
        self._status.grid(row=0, column=0, sticky="ew")

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.grid(row=1, column=0, sticky="e", pady=(6, 0))
        self._btn_back = ctk.CTkButton(
            btns, text="Back", width=70, command=self._on_back
        )
        self._btn_back.pack(side="left", padx=4)
        self._btn_next = ctk.CTkButton(
            btns, text="Next", width=70, command=self._on_next
        )
        self._btn_next.pack(side="left", padx=4)
        self._btn_cancel = ctk.CTkButton(
            btns, text="Skip", width=70, fg_color="#6b7280",
            hover_color="#4b5563", command=self._on_close_request,
        )
        self._btn_cancel.pack(side="left", padx=4)

    def _set_status(self, label, ok, text) -> None:
        """Colour a status label: None=info, True=pass, False=fail."""
        color = COLOR_INFO if ok is None else (COLOR_PASS if ok else COLOR_FAIL)
        label.configure(text=text, text_color=color)

    # ------------------------------------------------------------------
    # Wizard pages
    # ------------------------------------------------------------------

    def _build_wizard(self) -> None:
        self._pages = [
            self._make_step_page(self._make_key_section),
            self._make_step_page(self._make_mic_section, settings_mode=False),
            self._make_step_page(self._make_cal_section),
            self._make_step_page(self._make_hotkey_section, settings_mode=False),
            self._make_step_page(self._make_voice_section),
            self._make_summary_page(),
        ]
        self._show_page(0)

    def _make_step_page(self, builder, *args, **kwargs):
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        builder(frame, *args, **kwargs)
        return frame

    def _show_page(self, index: int) -> None:
        self._page_index = index
        for frame in self._pages:
            frame.grid_forget()
        self._pages[index].grid(row=0, column=0, sticky="nsew")

        total_steps = len(STEP_NAMES)
        if index < total_steps:
            self._header.configure(
                text=f"Step {index + 1} of {total_steps} — {STEP_NAMES[index]}"
            )
            self._btn_next.configure(text="Next")
        else:
            self._refresh_summary()
            self._header.configure(text="Setup summary")
            self._btn_next.configure(text="Finish")
        self._btn_back.configure(state="normal" if index > 0 else "disabled")

    def _on_back(self) -> None:
        if self._page_index > 0:
            self._show_page(self._page_index - 1)

    def _on_next(self) -> None:
        if self._page_index >= len(self._pages) - 1:
            self._on_close_request_finished()
            return
        self._show_page(self._page_index + 1)

    def _on_close_request_finished(self) -> None:
        """Finish pressed on the summary: close without the warning."""
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    def _make_summary_page(self):
        frame = ctk.CTkFrame(self._body, fg_color="transparent")
        self._summary_text = ctk.CTkLabel(
            frame, text="", justify="left", anchor="nw",
            font=ctk.CTkFont(size=14),
        )
        self._summary_text.pack(fill="both", expand=True, pady=(8, 0))
        return frame

    def _refresh_summary(self) -> None:
        labels = {
            "key": "API key",
            "mic": "Microphone",
            "calibration": "Noise calibration",
            "hotkey": "Hotkey",
            "voice": "Voice test",
        }
        rows = []
        for key, name in labels.items():
            value = self._results.get(key)
            outcome = "Pass" if value else ("Fail" if value is False else "Skipped")
            rows.append(f"{name}: {outcome}")
        text = "\n".join(rows)
        if not self._wizard_completed():
            text += (
                "\n\nWarning: Jarvis will run with limited functionality "
                "until the API key and calibration are done. You can finish "
                "setup later from the gear icon."
            )
        self._summary_text.configure(text=text)

    # ------------------------------------------------------------------
    # Section: API key (wizard step 1 + settings tab)
    # ------------------------------------------------------------------

    def _make_key_section(self, parent, settings_mode: bool = False) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        ctk.CTkLabel(
            frame,
            text=(
                "Paste your Gemini API key. It is tested with one small "
                "request and then saved in Windows Credential Manager — "
                "never in a file."
            ),
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x")
        row.grid_columnconfigure(0, weight=1)
        self._key_entry = ctk.CTkEntry(row, show="•", placeholder_text="Gemini API key")
        self._key_entry.grid(row=0, column=0, sticky="ew")
        self._btn_key_show = ctk.CTkButton(
            row, text="Show", width=64, command=self._toggle_key_visibility
        )
        self._btn_key_show.grid(row=0, column=1, padx=(8, 0))

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x", pady=(10, 0))
        self._btn_key_test = ctk.CTkButton(
            btn_row, text="Test & Save", width=110, command=self._on_test_key
        )
        self._btn_key_test.pack(side="left")
        if settings_mode:
            self._btn_key_remove = ctk.CTkButton(
                btn_row, text="Remove saved key", width=130,
                fg_color="#6b7280", hover_color="#4b5563",
                command=self._on_remove_key,
            )
            self._btn_key_remove.pack(side="left", padx=(8, 0))

        self._key_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._key_status.pack(fill="x", pady=(8, 0))

        if secrets.get_key():
            self._set_status(
                self._key_status, None,
                "A key is already saved. You can replace it or continue.",
            )

    def _toggle_key_visibility(self) -> None:
        hidden = self._key_entry.cget("show") == "•"
        self._key_entry.configure(show="" if hidden else "•")
        self._btn_key_show.configure(text="Hide" if hidden else "Show")

    def _on_test_key(self) -> None:
        key = self._key_entry.get().strip()
        if not key:
            self._results["key"] = False
            self._set_status(self._key_status, False, "No API key was entered.")
            return
        self._btn_key_test.configure(state="disabled", text="Testing…")
        self._set_status(self._key_status, None, "Testing the key…")
        self._run_worker(lambda: self._wizard.key_tester(key), self._after_key_test)

    def _after_key_test(self, kind, detail) -> None:
        self._btn_key_test.configure(state="normal", text="Test & Save")
        if kind == "error":
            self._results["key"] = False
            self._set_status(self._key_status, False, f"Test failed: {detail}")
            return
        ok, message = detail
        if not ok:
            self._results["key"] = False
            self._set_status(self._key_status, False, message)
            return
        try:
            secrets.set_key(self._key_entry.get().strip())
        except Exception as exc:
            self._results["key"] = False
            self._set_status(
                self._key_status, False,
                f"The key works but could not be saved: {exc}",
            )
            return
        self._results["key"] = True
        self._set_status(self._key_status, True, "API key works and was saved.")

    def _on_remove_key(self) -> None:
        try:
            secrets.delete_key()
            self._results["key"] = False
            self._set_status(self._key_status, None, "Saved key removed.")
        except Exception as exc:
            self._set_status(self._key_status, False, f"Could not remove the key: {exc}")

    # ------------------------------------------------------------------
    # Section: Microphone (wizard step 2 + settings recalibration)
    # ------------------------------------------------------------------

    def _make_mic_section(self, parent, settings_mode: bool = False) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        if settings_mode:
            ctk.CTkLabel(
                frame,
                text="Recalibrate the microphone: stay quiet for about two seconds.",
                wraplength=460, justify="left", anchor="w",
            ).pack(fill="x", pady=(0, 8))
            self._mic_threshold_label = ctk.CTkLabel(
                frame, text=self._threshold_text(), anchor="w", justify="left"
            )
            self._mic_threshold_label.pack(fill="x", pady=(0, 4))
            self._btn_recal = ctk.CTkButton(
                frame, text="Recalibrate", width=110, command=self._on_recalibrate
            )
            self._btn_recal.pack(anchor="w", pady=(6, 0))
            self._mic2_status = ctk.CTkLabel(
                frame, text="", justify="left", anchor="w", wraplength=460
            )
            self._mic2_status.pack(fill="x", pady=(8, 0))
            return

        ctk.CTkLabel(
            frame,
            text=(
                "Say a normal sentence, then pause. Jarvis will show what "
                "it heard. You can retry as many times as you like."
            ),
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))
        self._btn_mic = ctk.CTkButton(
            frame, text="Start listening", width=130, command=self._on_mic_test
        )
        self._btn_mic.pack(anchor="w", pady=(6, 0))
        self._mic_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._mic_status.pack(fill="x", pady=(8, 0))
        self._mic_transcript = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self._mic_transcript.pack(fill="x", pady=(4, 0))

    def _threshold_text(self) -> str:
        try:
            sr_recognizer = self._wizard.mic._sr_recognizer()
            return f"Current energy threshold: {int(sr_recognizer.energy_threshold)}"
        except Exception:
            return "Current energy threshold: unknown"

    def _on_mic_test(self) -> None:
        self._btn_mic.configure(state="disabled", text="Listening…")
        self._mic_transcript.configure(text="")
        self._set_status(self._mic_status, None, "Say a sentence now…")
        self._run_worker(
            lambda: self._wizard.mic.get_command(
                listen_timeout=8.0, phrase_time_limit=8.0
            ),
            self._after_mic_test,
        )

    def _after_mic_test(self, kind, detail) -> None:
        self._btn_mic.configure(state="normal", text="Retry")
        if kind == "error":
            self._results["mic"] = False
            self._set_status(self._mic_status, False, f"Microphone test failed: {detail}")
            return
        if detail.kind == ResultKind.SPEECH and detail.text:
            self._results["mic"] = True
            self._set_status(self._mic_status, True, "Microphone works.")
            self._mic_transcript.configure(text=f'Heard: "{detail.text}"')
        else:
            self._results["mic"] = False
            message = _MIC_FAILURES.get(
                detail.kind, detail.error_detail or detail.kind.value
            )
            self._set_status(self._mic_status, False, message)

    def _on_recalibrate(self) -> None:
        sm = self._wizard.state_machine
        if sm is not None and sm.get_state() != State.SLEEPING:
            self._set_status(
                self._mic2_status, False, "Put Jarvis to sleep before recalibrating."
            )
            return
        if self._wizard.feedback is not None:
            try:
                self._wizard.feedback.cancel()
            except Exception:
                pass
        self._btn_recal.configure(state="disabled", text="Calibrating…")
        self._set_status(self._mic2_status, None, "Calibrating… stay quiet.")
        self._run_worker(
            lambda: self._wizard.mic.calibrate_noise(1.5), self._after_calibrate
        )

    def _after_calibrate(self, kind, detail) -> None:
        self._btn_recal.configure(state="normal", text="Recalibrate")
        if kind == "error":
            self._set_status(
                self._mic2_status, False, f"Calibration failed: {detail}"
            )
            return
        try:
            self._mic_threshold_label.configure(text=self._threshold_text())
        except Exception:
            pass
        self._set_status(
            self._mic2_status, True, f"Calibrated. Energy threshold: {detail}."
        )

    # ------------------------------------------------------------------
    # Section: Noise calibration (wizard step 3)
    # ------------------------------------------------------------------

    def _make_cal_section(self, parent) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        ctk.CTkLabel(
            frame,
            text=(
                "Stay quiet for about two seconds while Jarvis measures "
                "the ambient noise. The result is saved automatically."
            ),
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))
        self._btn_cal = ctk.CTkButton(
            frame, text="Start calibration", width=140, command=self._on_calibrate
        )
        self._btn_cal.pack(anchor="w", pady=(6, 0))
        self._cal_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._cal_status.pack(fill="x", pady=(8, 0))

    def _on_calibrate(self) -> None:
        if self._wizard.feedback is not None:
            try:
                self._wizard.feedback.cancel()  # don't calibrate while speaking
            except Exception:
                pass
        self._btn_cal.configure(state="disabled", text="Calibrating…")
        self._set_status(self._cal_status, None, "Calibrating… stay quiet.")
        self._run_worker(
            lambda: self._wizard.mic.calibrate_noise(1.5), self._after_cal
        )

    def _after_cal(self, kind, detail) -> None:
        self._btn_cal.configure(state="normal", text="Recalibrate")
        if kind == "error":
            self._results["calibration"] = False
            self._set_status(self._cal_status, False, f"Calibration failed: {detail}")
            return
        self._results["calibration"] = True
        self._set_status(
            self._cal_status, True, f"Calibrated. Energy threshold: {detail}."
        )

    # ------------------------------------------------------------------
    # Section: Hotkey (wizard step 4 + settings tab)
    # ------------------------------------------------------------------

    def _make_hotkey_section(self, parent, settings_mode: bool = False) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        self._hotkey_var = ctk.StringVar(value=self._chosen_hotkey)

        if settings_mode:
            ctk.CTkLabel(
                frame,
                text="Choose the global wake/sleep hotkey, then test and save it.",
                wraplength=460, justify="left", anchor="w",
            ).pack(fill="x", pady=(0, 8))
            self._hotkey_current_label = ctk.CTkLabel(
                frame, text=f"Current hotkey: {self._chosen_hotkey}", anchor="w"
            )
            self._hotkey_current_label.pack(fill="x", pady=(0, 4))
            for hk in config.HOTKEY_ALTERNATIVES:
                ctk.CTkRadioButton(
                    frame, text=hk, variable=self._hotkey_var, value=hk
                ).pack(anchor="w", padx=8, pady=2)
            self._btn_hotkey_save = ctk.CTkButton(
                frame, text="Test & Save", width=110, command=self._on_hotkey_save
            )
            self._btn_hotkey_save.pack(anchor="w", pady=(8, 0))
            self._hotkey2_status = ctk.CTkLabel(
                frame, text="", justify="left", anchor="w", wraplength=460
            )
            self._hotkey2_status.pack(fill="x", pady=(8, 0))
            return

        ctk.CTkLabel(
            frame,
            text=f"Press {self._hotkey_var.get()} within 10 seconds. If it "
                 "is taken by another app, pick an alternative below.",
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))
        self._btn_hotkey = ctk.CTkButton(
            frame, text="Start test", width=110, command=self._on_hotkey_test
        )
        self._btn_hotkey.pack(anchor="w", pady=(6, 0))
        self._hotkey_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._hotkey_status.pack(fill="x", pady=(8, 0))
        self._hotkey_alt_frame: "ctk.CTkFrame | None" = None

    def _test_hotkey_blocking(self, hotkey: str):
        """Register a temporary hotkey and wait for a press (worker thread).

        Returns ``(ok, detail)``. The temporary registration is always
        removed, even on failure, so it never leaks.
        """
        event = threading.Event()
        try:
            handle = keyboard.add_hotkey(hotkey, event.set)
        except Exception as exc:
            return False, f"Could not register {hotkey}: {exc}"
        try:
            if not event.wait(timeout=10.0):
                return False, "No key press detected within 10 seconds."
            return True, hotkey
        finally:
            try:
                keyboard.remove_hotkey(handle)
            except Exception:
                pass

    def _on_hotkey_test(self) -> None:
        hotkey = self._hotkey_var.get().strip()
        self._btn_hotkey.configure(state="disabled", text="Waiting for key press…")
        self._set_status(self._hotkey_status, None, f"Press {hotkey} now (10 seconds).")
        self._run_worker(
            lambda: self._test_hotkey_blocking(hotkey), self._after_hotkey_test
        )

    def _after_hotkey_test(self, kind, detail) -> None:
        self._btn_hotkey.configure(state="normal", text="Test again")
        if kind == "error":
            self._results["hotkey"] = False
            self._set_status(self._hotkey_status, False, f"Test failed: {detail}")
            self._show_hotkey_alternatives()
            return
        ok, message = detail
        if not ok:
            self._results["hotkey"] = False
            self._set_status(self._hotkey_status, False, message)
            self._show_hotkey_alternatives()
            return
        self._results["hotkey"] = True
        self._chosen_hotkey = message
        saved = self._save_settings()
        note = "" if saved else " (Warning: could not save to settings.)"
        self._set_status(
            self._hotkey_status, True, f"{message} works.{note}"
        )

    def _show_hotkey_alternatives(self) -> None:
        """Show alternative hotkey radio buttons after a failed test."""
        if self._hotkey_alt_frame is not None:
            return
        self._hotkey_alt_frame = ctk.CTkFrame(
            self._pages[3], fg_color="transparent"
        )
        self._hotkey_alt_frame.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(
            self._hotkey_alt_frame,
            text="Try one of these instead:",
            anchor="w", justify="left",
        ).pack(fill="x")
        for hk in config.HOTKEY_ALTERNATIVES:
            ctk.CTkRadioButton(
                self._hotkey_alt_frame, text=hk,
                variable=self._hotkey_var, value=hk,
            ).pack(anchor="w", padx=8, pady=2)

    def _reregister_blocking(self, hotkey: str):
        """Swap the live hotkey on a worker thread (settings mode)."""
        self._wizard.state_machine.reregister_hotkey(hotkey)
        return hotkey

    def _on_hotkey_save(self) -> None:
        new_hotkey = self._hotkey_var.get().strip()
        sm = self._wizard.state_machine
        current = self._wizard.settings_store.load().hotkey
        if new_hotkey == current and sm is not None and sm.is_hotkey_registered():
            self._set_status(
                self._hotkey2_status, None, f"{new_hotkey} is already active."
            )
            return
        self._btn_hotkey_save.configure(state="disabled", text="Saving…")
        self._set_status(self._hotkey2_status, None, f"Registering {new_hotkey}…")
        self._run_worker(
            lambda: self._reregister_blocking(new_hotkey), self._after_hotkey_save
        )

    def _after_hotkey_save(self, kind, detail) -> None:
        self._btn_hotkey_save.configure(state="normal", text="Test & Save")
        if kind == "error":
            self._set_status(
                self._hotkey2_status, False,
                f"Could not register {detail}. The previous hotkey still works.",
            )
            return
        new_hotkey = detail
        self._chosen_hotkey = new_hotkey
        saved = self._save_settings()
        try:
            self._hotkey_current_label.configure(text=f"Current hotkey: {new_hotkey}")
            self._wizard.hud.set_hotkey_label(new_hotkey)
        except Exception:
            pass
        note = "" if saved else " (Warning: could not save to settings.)"
        self._set_status(
            self._hotkey2_status, True, f"{new_hotkey} is now the hotkey.{note}"
        )

    # ------------------------------------------------------------------
    # Section: Voice test (wizard step 5)
    # ------------------------------------------------------------------

    def _make_voice_section(self, parent) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        ctk.CTkLabel(
            frame,
            text="Jarvis will speak one line. Make sure your speakers are on.",
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))
        self._btn_speak = ctk.CTkButton(
            frame, text="Speak test line", width=130, command=self._on_speak_test
        )
        self._btn_speak.pack(anchor="w", pady=(6, 0))

        answer_row = ctk.CTkFrame(frame, fg_color="transparent")
        answer_row.pack(anchor="w", pady=(10, 0))
        self._btn_voice_yes = ctk.CTkButton(
            answer_row, text="Yes — I heard it", width=140,
            command=self._on_voice_yes,
        )
        self._btn_voice_yes.pack(side="left", padx=(0, 8))
        self._btn_voice_no = ctk.CTkButton(
            answer_row, text="No", width=70,
            fg_color="#6b7280", hover_color="#4b5563",
            command=self._on_voice_no,
        )
        self._btn_voice_no.pack(side="left")

        self._voice_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._voice_status.pack(fill="x", pady=(8, 0))

    def _on_speak_test(self) -> None:
        try:
            self._wizard.feedback.speak(
                "Hello. I am Jarvis. If you can hear this, the voice test passed."
            )
            self._set_status(
                self._voice_status, None, "Did you hear Jarvis speak? Press Yes or No."
            )
        except Exception as exc:
            self._set_status(self._voice_status, False, f"Could not speak: {exc}")

    def _on_voice_yes(self) -> None:
        self._results["voice"] = True
        self._set_status(self._voice_status, True, "Voice test passed.")

    def _on_voice_no(self) -> None:
        self._results["voice"] = False
        self._set_status(
            self._voice_status, False,
            "Check the system volume and the default output device, then "
            "press Speak test line again.",
        )

    # ------------------------------------------------------------------
    # Settings tabs
    # ------------------------------------------------------------------

    def _build_settings(self) -> None:
        tabs = ctk.CTkTabview(self._body)
        tabs.grid(row=0, column=0, sticky="nsew")
        tabs.add("API key")
        tabs.add("Microphone")
        tabs.add("Hotkey")
        tabs.add("Provider")

        self._make_key_section(tabs.tab("API key"), settings_mode=True)
        self._make_mic_section(tabs.tab("Microphone"), settings_mode=True)
        self._make_hotkey_section(tabs.tab("Hotkey"), settings_mode=True)
        self._make_provider_section(tabs.tab("Provider"))

        self._header.configure(text="Settings")
        self._btn_back.grid_remove()
        self._btn_next.grid_remove()
        self._btn_cancel.configure(text="Close")

    def _make_provider_section(self, parent) -> None:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        ctk.CTkLabel(
            frame,
            text="Choose the LLM provider used to interpret commands and answer questions.",
            wraplength=460, justify="left", anchor="w",
        ).pack(fill="x", pady=(0, 8))

        current = self._wizard.settings_store.load().llm_provider
        self._provider_var = ctk.StringVar(value=current)
        ctk.CTkRadioButton(
            frame, text="Gemini (active)",
            variable=self._provider_var, value="gemini",
        ).pack(anchor="w", padx=8, pady=2)
        ctk.CTkRadioButton(
            frame, text="NVIDIA NIM (not configured yet)",
            variable=self._provider_var, value="nim", state="disabled",
        ).pack(anchor="w", padx=8, pady=2)

        ctk.CTkLabel(
            frame,
            text="NIM will be enabled in a later step. Gemini is used for "
                 "command interpretation and for answers.",
            wraplength=460, justify="left", anchor="w", text_color=COLOR_INFO,
        ).pack(fill="x", pady=(8, 0))

        self._btn_provider_save = ctk.CTkButton(
            frame, text="Save", width=90, command=self._on_provider_save
        )
        self._btn_provider_save.pack(anchor="w", pady=(10, 0))
        self._provider_status = ctk.CTkLabel(
            frame, text="", justify="left", anchor="w", wraplength=460
        )
        self._provider_status.pack(fill="x", pady=(8, 0))

    def _on_provider_save(self) -> None:
        provider = self._provider_var.get()
        if provider != "gemini":
            self._set_status(
                self._provider_status, False,
                "Only Gemini is available right now.",
            )
            return
        current = self._wizard.settings_store.load()
        settings = Settings(hotkey=current.hotkey, llm_provider=provider)
        if not self._wizard.settings_store.save(settings):
            self._set_status(self._provider_status, False, "Could not save settings.")
            return
        changed = current.llm_provider != provider
        if changed and self._wizard.apply_provider is not None:
            try:
                self._wizard.apply_provider(provider)
            except Exception as exc:
                log.exception("Provider change failed")
                self._set_status(
                    self._provider_status, False, f"Provider change failed: {exc}"
                )
                return
        self._set_status(self._provider_status, True, "Provider saved.")

    # ------------------------------------------------------------------
    # Settings persistence helper
    # ------------------------------------------------------------------

    def _save_settings(self) -> bool:
        """Persist the current hotkey choice (provider unchanged)."""
        return self._wizard.save_hotkey(self._chosen_hotkey)
