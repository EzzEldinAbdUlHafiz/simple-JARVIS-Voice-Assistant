# Step 11 — Setup Wizard, Settings and Session Mode

**Status:** Planned, not started  
**Depends on:** Steps 1–10 complete (186 tests passing)  
**Source of truth:** `JARVIS Step-by-Step Build Guide.md`, Step 11  
**Target date:** 2026-12-13

---

## 1. Goal

Build the first-run setup experience and the settings surface that the rest of the app
already assumes:

1. A five-step first-run wizard that runs once on a fresh machine and shows **pass or
   fail** for each step.
2. A settings gear that lets the user change the API key, recalibrate the microphone,
   change the global hotkey, and choose the LLM provider.
3. A **session mode** that skips the wizard and instead runs a quick self-check
   (key works, mic works, hotkey registered), reporting exactly which check failed.
4. First-run detection based on the absence of a saved API key **or** the absence of
   the calibration file.

Nothing outside Step 11 is added. Risk tiers, tools, the LLM layer, the HUD design,
and the confirmation flow stay as they are.

---

## 2. Decisions (confirmed with Ezz Eldin)

| Decision | Choice |
|---|---|
| Non-secret settings storage | `%APPDATA%\Jarvis\settings.json` through a new `core/settings.py` |
| API key storage | Unchanged: Windows Credential Manager through `core/secrets.py` (keyring) |
| Calibration storage | Unchanged: `%APPDATA%\Jarvis\calibration.json` |
| Session mode when a check fails | Show exactly which checks failed, then continue to the HUD |
| Closing/skipping the wizard early | Allowed, with a clear warning; the gear remains available to finish setup |
| LLM provider choice | Gemini selectable and active; NIM shown but disabled and labelled “not configured yet” |

---

## 3. Current state and gaps

### What exists

| Area | Current implementation |
|---|---|
| API key | `core/secrets.py` (`get_key`, `set_key`, `delete_key`). No UI anywhere writes the key. |
| Calibration | `MicrophoneSource.calibrate_noise()` in `core/listener.py` persists to `config.CALIBRATION_PATH`. No UI calls it. |
| Settings | Hard-coded in `config.py` (`DEFAULT_HOTKEY`, `LLM_PROVIDER`, `LLM_MODEL`). No settings file. |
| HUD gear | `ui/hud.py::_on_gear` shows `messagebox.showinfo("Settings", "Settings wizard is a stub (Step 11).")`. |
| Wizard | `ui/setup_wizard.py` is a three-method `NotImplementedError` stub. |
| First-run check | None. `main.py` always sleeps and starts the loop. |
| Session mode | None. `main.py` has no CLI arguments. |
| Hotkey changes | `StateMachine.register_hotkey()` refuses to re-register once registered. No rollback logic. |
| Provider changes | `main.py` builds the provider once at startup from `config.LLM_PROVIDER`. |

### Verified environment facts

- `pytest` currently reports **186 passed** in ~31 s.
- `%APPDATA%\Jarvis` currently contains `commands.jsonl` and `cues/`, but **no
  `calibration.json`**, so first-run detection will correctly trigger the wizard on
  this machine.
- Python is 3.12.10 inside `.venv`.
- The HUD is a normal resizable `CTkToplevel`-free window; `WS_EX_NOACTIVATE` was
  removed in Step 8, so a setup window can receive keyboard focus normally.

---

## 4. Architecture changes

### Current startup

```
HUD created (main thread)
StateMachine, registry, LLM provider, services built
ListeningLoop built, callbacks wired
hotkey registered
loop.start()
HUD shown; root.mainloop()
```

### Target startup

```
settings loaded (hotkey, provider)
HUD created (main thread)
StateMachine, registry, provider, services built
ListeningLoop built, callbacks wired
hud.on_settings wired to the setup/settings window
HUD shown
root.after(50, _startup) scheduled; root.mainloop()
    _startup:
        if --session:
            register hotkey (record success/failure)
            run self-check (key, mic, hotkey)
            show per-check results, continue regardless
        elif first run (no key OR no calibration):
            run five-step wizard (skippable)
            register chosen hotkey
        else:
            register chosen hotkey
        start listening loop
```

The wizard runs **before** the real hotkey is registered, so it can test a temporary
hotkey cleanly. Settings opened later use the live re-registration path instead.

### Threading rules (must not be violated)

- Tk/customtkinter calls only on the main thread.
- Every blocking call (Gemini test request, `mic.get_command()`, `calibrate_noise`,
  temporary hotkey wait) runs on a worker thread.
- Worker results return to the UI through a `queue.Queue` polled with
  `root.after(50, ...)`, never by touching widgets from the worker.
- The wizard/settings window is modal (`transient` + `grab_set`) and topmost, because
  the HUD is topmost.
- Opening settings puts Jarvis to sleep first (`StateMachine.transition(State.SLEEPING)`)
  so no microphone capture and the settings window do not compete for the device.
  Recalibration refuses to start unless the state is SLEEPING.

---

## 5. File-by-file plan

| File | Type | Work |
|---|---|---|
| `config.py` | edit | Add `SETTINGS_PATH`, `HOTKEY_ALTERNATIVES`, `SESSION_MODE = False`. No other constants change. |
| `core/settings.py` | **new** | `Settings` dataclass, `SettingsStore.load()`, `SettingsStore.save()`, validation, atomic write. |
| `core/llm/gemini.py` | edit | Add `test_api_key(api_key, model_name=None) -> tuple[bool, str]` using one minimal request and the existing `_classify_error`. Never logs the key. |
| `core/state_machine.py` | edit | Add `reregister_hotkey(new_hotkey)` with rollback and `is_hotkey_registered()`. |
| `core/llm/processor.py` | edit | Add `set_provider(provider)`. |
| `main.py` (`_LlmWithExecutor`) | edit | Delegate `set_provider()` to the wrapped `LLMProcessor`. |
| `ui/setup_wizard.py` | rewrite | `SetupWizard` orchestration + `WizardWindow` / `SettingsWindow` UI. |
| `ui/hud.py` | edit | `on_settings` callback replaces the gear stub; `set_hotkey_label(hotkey)`; keep `answer_queue` untouched. |
| `main.py` | edit | `argparse --session`; load settings; provider/hotkey from settings; `_startup` callback; wizard/self-check; gear wiring; apply live changes. |
| `run.bat` | edit | Forward arguments: `python main.py %*` so `run.bat --session` works. |
| `tests/test_settings.py` | **new** | Load/save/defaults/corruption/validation/atomic failure. |
| `tests/test_setup_wizard.py` | **new** | First-run detection, self-check, key validation, settings apply helpers. |
| `tests/test_state_machine.py` | edit | Add re-registration success, rollback, `is_hotkey_registered`. |
| `BUILD_PROGRESS.md` | edit | Step 11 section with checkpoints, deviations, test count. |
| `README.md` | edit | First-run, settings, session mode, where settings are stored. |
| `STEP11_MANUAL_TESTING.md` | **new** | Forced-failure and happy-path manual checks. |

No other module changes are needed. The risk table, tool registry, executor,
confirmation flow, listener loop, feedback worker, and result handler stay untouched.

---

## 6. Detailed implementation stages

Implement in this order; run the full test suite after each stage.

### Stage 1 — Persistence (`core/settings.py` + `config.py`)

**`config.py` additions**

```python
SETTINGS_PATH = APP_DATA_DIR / "settings.json"

HOTKEY_ALTERNATIVES = [
    "ctrl+alt+j",
    "ctrl+shift+j",
    "alt+shift+j",
    "ctrl+alt+k",
]

SESSION_MODE = False   # CLI --session overrides this
```

`SETTINGS_PATH` must be defined after `APP_DATA_DIR`.

**`core/settings.py`**

```python
@dataclass
class Settings:
    hotkey: str = config.DEFAULT_HOTKEY
    llm_provider: str = config.LLM_PROVIDER   # only "gemini" accepted for now

class SettingsStore:
    def __init__(self, path: Path = config.SETTINGS_PATH) -> None: ...
    def load(self) -> Settings: ...
    def save(self, settings: Settings) -> bool: ...
```

Rules:

- Missing file → defaults (`config.DEFAULT_HOTKEY`, `config.LLM_PROVIDER`).
- Corrupt JSON / wrong types / unreadable → defaults; never raise.
- `hotkey` must be a non-empty `str`, otherwise default.
- `llm_provider` must be `"gemini"`; `"nim"` and anything else fall back to
  `"gemini"` (NIM is a stub and is disabled in the UI).
- `save()` writes pretty JSON to a temporary file in the same directory, then
  `os.replace()` for atomicity. On any exception: log, return `False`, never raise.
- Parent directory is created if missing.
- File contents:

```json
{
  "hotkey": "ctrl+alt+j",
  "llm_provider": "gemini"
}
```

No `wizard_completed` flag: Step 11 explicitly says detect first run by the absence
of the key and calibration file.

### Stage 2 — API key test (`core/llm/gemini.py`)

Add a standalone helper next to `_classify_error`:

```python
def test_api_key(api_key: str, model_name: str | None = None) -> tuple[bool, str]:
    """Send one tiny request. Returns (ok, spoken-ready message)."""
```

Rules:

- Empty/whitespace key → `(False, "No API key was entered.")`.
- Reuses `genai.configure()` + `GenerativeModel(model_name or config.LLM_MODEL)` and
  one `generate_content("Reply with the single word OK.", temperature=0,
  request_options={"timeout": config.LLM_TIMEOUT})`.
- Success → `(True, "API key works.")`.
- Failure → classify with the existing `_classify_error(exc)` and return
  `(False, err.spoken_message)`.
- Never log, print, or return the key. No retries (one request only).
- The wizard saves the key with `secrets.set_key()` **only after** a successful test.

### Stage 3 — Hotkey re-registration (`core/state_machine.py`)

```python
def is_hotkey_registered(self) -> bool: ...

def reregister_hotkey(self, new_hotkey: str) -> None:
    """Register new_hotkey, replacing the current one. Rolls back on failure."""
```

Algorithm:

1. Read `old_hotkey` / `_registered` under the lock.
2. If an old hotkey is registered, `keyboard.remove_hotkey(old_hotkey)`.
3. Try `keyboard.add_hotkey(new_hotkey, self.toggle_wake)`.
4. On failure: re-add the old hotkey if there was one; restore `_hotkey`; raise the
   same clear `RuntimeError` text used by `register_hotkey` (mentions hotkey
   conflicts and alternate keys).
5. On success: store the new hotkey, mark registered.
6. Keep `register_hotkey()` unchanged for first registration, or implement it in terms
   of `reregister_hotkey()` internally — keep existing tests green.

Note: the wizard’s temporary test in Stage 4 uses raw `keyboard.add_hotkey` /
`remove_hotkey` and runs **before** `register_hotkey()` is called by `main.py`.
Settings changes use `reregister_hotkey()`.

### Stage 4 — Wizard UI (`ui/setup_wizard.py`)

Replace the stub with:

```python
class SetupWizard:
    def __init__(
        self,
        hud,
        *,
        mic,
        feedback,
        state_machine,
        settings_store,
        key_tester=test_api_key,
        apply_provider=None,
    ) -> None: ...

    def is_first_run(self) -> bool: ...
    def run_wizard(self) -> bool: ...        # True if key and calibration both passed
    def open_settings(self) -> None: ...    # gear entry point
    def session_self_check(self) -> dict[str, dict]: ...
    def show_self_check(self, results: dict) -> None: ...
    def close(self) -> None: ...            # called from HUD close handler
```

**Window class: `WizardWindow(ctk.CTkToplevel)`**

- Size ~560×460, centered over the HUD.
- `transient(hud.root)`, `attributes("-topmost", True)`, `grab_set()`, `focus_force()`.
- Title: “JARVIS Setup” (wizard) / “JARVIS Settings” (settings).
- Header: “Step N of 5 — <name>”.
- Footer: Back, Next, Skip/Cancel, status line.
- `WM_DELETE_WINDOW` and Skip both call a confirmation dialog:
  “Setup is incomplete. Jarvis may not work fully. Continue anyway?” → close if yes.
- Worker pattern:

```python
def _run_worker(self, fn):
    def target():
        try:
            result = fn()
        except Exception as exc:
            result = ("error", str(exc))
        self._worker_results.put(result)
    threading.Thread(target=target, daemon=True).start()
    self.root.after(50, self._poll_worker)
```

All pages use this; no blocking call on the main thread.

#### Page 1 — API key

- Masked `CTkEntry` (`show="•"`), optional “show” checkbox.
- Status label: “No key saved” / “Key saved” / test result.
- `Test & Save` button → worker calls `key_tester(key)`.
- Pass → `secrets.set_key(key)`, status green “API key works and was saved.”
- Fail → red message from the helper; entry stays editable; key is not saved.
- “Remove saved key” button (settings mode only) → `secrets.delete_key()`.

#### Page 2 — Microphone check

- Instruction: “Say a normal sentence, then pause.”
- `Start` / `Retry` → worker calls `mic.get_command(listen_timeout=8.0,
  phrase_time_limit=8.0)`.
- `SPEECH` → show transcript, step passes.
- `SILENCE` → “I didn’t hear anything. Check the microphone and try again.”
- `UNINTELLIGIBLE` → “I heard something but couldn’t understand it. Try again.”
- `SERVICE_FAILURE` → connection message; retry.
- `MIC_ERROR` → device message; retry.

#### Page 3 — Noise calibration

- Instruction: “Stay quiet for about two seconds.”
- Before starting: `feedback.cancel()` so Jarvis is not speaking during calibration.
- Worker calls `mic.calibrate_noise(1.5)`; returns threshold.
- Pass → show “Calibrated: energy threshold NNN” and confirm
  `config.CALIBRATION_PATH` exists.
- Error → red message + Retry.
- Calibration persists through the existing `MicrophoneSource._save_calibration()`.

#### Page 4 — Hotkey test

- Show the current hotkey in a large label: “Press Ctrl+Alt+J now.”
- Test algorithm (worker):
  1. `event = threading.Event()`.
  2. `handle = keyboard.add_hotkey(hotkey, event.set)` inside `try`.
  3. Wait up to 10 s for `event`.
  4. **Always** `keyboard.remove_hotkey(handle or hotkey)` in `finally`.
- Pass → step passes; store `hotkey` in the pending wizard result.
- Fail/timeout or registration exception → show failure and a radio list from
  `config.HOTKEY_ALTERNATIVES`; the user picks one and presses `Test` again.
- The real `StateMachine` hotkey is registered only after the wizard closes.
- On completion, `settings_store.save(Settings(hotkey=chosen, provider=current))`.

#### Page 5 — Voice test

- `Speak test` button → `feedback.speak("Hello. I am Jarvis. If you can hear
  this, the voice test passed.")`.
- Show Yes/No buttons: “Did you hear Jarvis?”
- Yes → step passes.
- No → tips (system volume, default output device, TTS voice) + Retry.
- Do not block on `feedback.idle`; the Yes/No question is the confirmation.
- Finish page: summary of all five steps (pass/fail) and Close. If key or calibration
  is missing, print the warning that Jarvis will run with limited functionality.

### Stage 5 — Settings window (same module)

`open_settings()` opens `WizardWindow(mode="settings")` with four sections and no
Back/Next sequencing:

1. **API key** — masked entry, current status, Test & Save, Remove key.
2. **Microphone** — current threshold (read from `sr_recognizer.energy_threshold`),
   `Recalibrate` button. Refuse if `state_machine.get_state() != State.SLEEPING`
   with the message “Put Jarvis to sleep before recalibrating.” Reuses
   `mic.calibrate_noise(1.5)` on a worker.
3. **Hotkey** — current key, alternatives list, `Test & Save`:
   - Test with a temporary raw hotkey as in the wizard (only if not currently
     registered by `StateMachine`), or call `state_machine.reregister_hotkey(new)`.
     Prefer `reregister_hotkey()` because it handles rollback.
   - On success: `settings_store.save(...)`, update `hud.set_hotkey_label(new)`.
   - On failure: keep the old hotkey working, show the rollback error.
4. **Provider** — dropdown with:
   - `Gemini (active)` — enabled.
   - `NVIDIA NIM (not configured yet)` — disabled.
   - Save applies `settings.llm_provider` and, if changed, calls
     `apply_provider("gemini")` to rebuild the provider live through
     `_LlmWithExecutor.set_provider()`.

`open_settings()` first puts Jarvis to sleep (`StateMachine.transition(State.SLEEPING)`)
and closes any existing settings window before creating a new one (single instance).

### Stage 6 — HUD changes (`ui/hud.py`)

- `self.on_settings = None` in `__init__`.
- `_on_gear()`:

```python
def _on_gear(self):
    if self.on_settings is not None:
        try:
            self.on_settings()
        except Exception:
            log.exception("Settings handler failed")
    else:
        messagebox.showinfo("Settings", "Settings are not available.")
```

- Add:

```python
def set_hotkey_label(self, hotkey: str) -> None:
    self._lbl_footer.configure(text=f"Hotkey: {hotkey}")
```

Must be called on the main thread.

### Stage 7 — Startup integration (`main.py`)

**CLI**

```python
def _parse_args():
    parser = argparse.ArgumentParser(description="JARVIS voice assistant")
    parser.add_argument("--session", action="store_true",
                        help="Skip the setup wizard and run a quick self-check.")
    return parser.parse_args()
```

`session_mode = args.session or config.SESSION_MODE`.

**Build order**

1. `settings_store = SettingsStore(config.SETTINGS_PATH)`
   `settings = settings_store.load()`
2. Create HUD, then `hud.set_hotkey_label(settings.hotkey)`.
3. `provider = _build_llm_provider(registry, settings.llm_provider)` — extend
   `_build_llm_provider` to accept an explicit name.
4. Build services, processor, executor, `_LlmWithExecutor`, result handler, loop as now.
5. `wizard = SetupWizard(hud, mic=mic, feedback=feedback, state_machine=sm,
   settings_store=settings_store, apply_provider=_apply_provider)`
   where `_apply_provider(name)` rebuilds the provider and calls
   `llm_processor.set_provider(new_provider)`.
6. `hud.on_settings = wizard.open_settings`.
7. Close handler: `wizard.close()`, `sm.unregister_hotkey()`, `loop.stop(...)`,
   `feedback.stop()` (guard `loop.stop` if never started — it already handles
   `_thread is None`).

**`_startup` callback**

```python
loop_started = False

def _startup():
    nonlocal loop_started

    if session_mode:
        hotkey_ok = True
        try:
            sm.register_hotkey(settings.hotkey)
        except RuntimeError as exc:
            hotkey_ok = False
            self_check_error = str(exc)
        results = wizard.session_self_check(hotkey_registered=hotkey_ok)
        wizard.show_self_check(results)
        loop.start()
        loop_started = True
        return

    if wizard.is_first_run():
        wizard.run_wizard()          # modal; returns True/False

    try:
        sm.register_hotkey(settings.hotkey)
    except RuntimeError as exc:
        wizard.show_hotkey_registration_error(exc)
        # Jarvis still starts; the HUD footer shows the attempted hotkey and the
        # gear can be used to pick another one.

    hud.set_hotkey_label(settings.hotkey)
    loop.start()
    loop_started = True
```

Then:

```python
hud.show()
hud.root.after(50, _startup)
hud.run()
```

**Live provider**

`LLMProcessor.set_provider(provider)`:

```python
def set_provider(self, provider) -> None:
    self._provider = provider
```

`_LlmWithExecutor.set_provider(provider)` delegates to `self._processor.set_provider`.

### Stage 8 — `run.bat`

Change the last line from `python main.py` to `python main.py %*` so
`run.bat --session` works. Document both forms in the README.

---

## 7. Behavioral specifications

### 7.1 First-run detection

```python
def is_first_run(self) -> bool:
    return secrets.get_key() is None or not config.CALIBRATION_PATH.exists()
```

- Key missing but calibration present → wizard runs (starts at the key page).
- Key present but calibration missing → wizard runs (starts at the key page; the key
  status shows “saved”, the user may press Next to calibrate).
- Both present → skip the wizard.
- Skip is allowed; the wizard will appear again on the next launch if the key or
  calibration is still missing. This matches the build guide and is intentional.

### 7.2 Session mode self-check

`session_self_check(hotkey_registered: bool)` returns a dict:

```python
{
    "key":   {"ok": bool, "detail": "..."},
    "mic":   {"ok": bool, "detail": "..."},
    "hotkey":{"ok": bool, "detail": "..."},
}
```

- **Key:** `test_api_key(secrets.get_key() or "")`.
- **Mic:** `mic.get_command(listen_timeout=8.0, phrase_time_limit=8.0)`; pass on
  `ResultKind.SPEECH`, otherwise include the typed failure reason.
- **Hotkey:** the boolean supplied by `main` after `register_hotkey()` succeeded.
- `show_self_check(results)` displays a single topmost dialog listing each row with
  PASS/FAIL and the detail. Closing the dialog continues to the HUD regardless of
  failures.
- No wizard pages, no calibration, no key entry in session mode.

### 7.3 Settings save behavior

- API key: save only after a successful test.
- Hotkey: save only after successful registration. On registration failure the old
  hotkey must still work (rollback).
- Provider: only “gemini” is savable; NIM remains disabled.
- Save failures show a red status line and never crash the app.

---

## 8. Test plan

### `tests/test_settings.py`

1. Missing file → defaults.
2. Round-trip save/load.
3. Corrupt JSON → defaults.
4. Non-dict JSON → defaults.
5. Missing/blank/non-string `hotkey` → default hotkey.
6. `llm_provider = "nim"` → coerced to `"gemini"`.
7. Unknown provider → `"gemini"`.
8. Save creates the parent directory.
9. Save uses a temporary file and leaves no `*.tmp` behind.
10. Save failure (monkeypatched `os.replace` raising) → returns `False`, no raise.

### `tests/test_setup_wizard.py`

1. `is_first_run()`: all four combinations of key present/absent × calibration
   present/absent using an injected key getter and a `tmp_path` calibration path.
2. Session self-check all pass (fake key tester, fake mic returning SPEECH, hotkey True).
3. Session self-check key fail → `key.ok is False`, others still evaluated.
4. Session self-check mic fail for each `ResultKind` (silence/unintelligible/service/
   mic error) → `mic.ok is False` and detail non-empty.
5. Session self-check hotkey False → `hotkey.ok is False`.
6. `test_api_key`: success with mocked `genai`; invalid key (PermissionDenied) →
   BadKey message; rate limit; timeout; empty key.
7. `test_api_key` never echoes the key in the returned message.
8. Settings apply helper saves the hotkey after a successful test; failure leaves the
   old value.
9. Provider apply helper only accepts Gemini.
10. `HOTKEY_ALTERNATIVES` is non-empty, lowercase, and contains the default.

### `tests/test_state_machine.py` additions

1. `reregister_hotkey()` success replaces the key and keeps `is_hotkey_registered()`
   True (mocked `keyboard`).
2. Registration failure rolls back to the old hotkey and raises `RuntimeError`.
3. Failure when no previous hotkey leaves the machine unregistered.
4. `is_hotkey_registered()` reflects register/unregister.

### Regression

- Full suite must stay green. Expected count: **~205+ tests** (186 + ~20 new).

---

## 9. Manual verification checklist

### First run

1. Put Jarvis to sleep if running. Delete the key:
   `python -c "from core.secrets import delete_key; delete_key()"`.
2. Rename `%APPDATA%\Jarvis\calibration.json` if present.
3. Launch `run.bat`. The wizard appears on top of the HUD.
4. API key step: paste a valid key → “API key works and was saved.”
5. Microphone step: say a sentence → transcript appears.
6. Calibration step: stay quiet → threshold appears and `calibration.json` is created.
7. Hotkey step: press `Ctrl+Alt+J` → pass. (Then test a deliberately wrong key with
   a different app holding it, choose an alternative, and confirm it passes.)
8. Voice step: hear the test line → Yes → Close.
9. The HUD appears; press the hotkey → LISTENING; speak “what time is it” → time is
   spoken.
10. Close and relaunch → the wizard does **not** appear.

### Forced failures

| Force | Expected |
|---|---|
| Bad API key (`invalid-key`) | Red message: invalid key; key not saved |
| No microphone / unplugged | Red mic-device message; Retry available |
| Stay silent during mic check | “I didn’t hear anything…” |
| Mumble during mic check | “I heard something but couldn’t understand it…” |
| Never press the hotkey | 10 s timeout; alternatives list shown |
| Mute the speakers and answer No | Tips shown; Retry available |
| Disable network, then test key | Distinct connection/timeout message |
| Close the wizard early | Confirmation warning; HUD still starts |
| Recalibrate while LISTENING | “Put Jarvis to sleep before recalibrating.” |

### Settings gear

1. Open the gear → Jarvis goes to SLEEPING; the settings window appears topmost.
2. Change the hotkey to an alternative → save → footer updates → old hotkey does
   nothing, new hotkey wakes Jarvis.
3. Recalibrate → threshold changes.
4. Change the key → test → save.
5. Provider dropdown: NIM is disabled; Gemini is selected.
6. Close the window → HUD remains usable.

### Session mode

1. `run.bat --session` (or `.venv\Scripts\python main.py --session`).
2. No wizard appears.
3. The self-check dialog lists key, mic, hotkey with PASS/FAIL.
4. Force one failure (delete the key) → exactly the key row fails; after closing,
   the HUD continues to run.

### Housekeeping

- Command log still appends to `%APPDATA%\Jarvis\commands.jsonl`.
- Voice notes still save to the project `voice notes/` folder.
- No new threads left running after closing the HUD.
- `pytest -q` green.

---

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| UI freeze during key test/mic/calibration | All blocking calls on worker threads; poll with `after(50)`. |
| Hotkey change leaves the machine without a working key | `reregister_hotkey()` removes the new key and re-adds the old one on failure; the wizard tests before the real registration. |
| Temporary test hotkey left registered | `try/finally` always removes the temporary handle. |
| Mic contention between the wizard and the listening loop | Wizard runs before `loop.start()`; settings put Jarvis to SLEEPING and recalibration refuses otherwise. |
| Keyring backend unavailable | `get_key()` returns None → wizard runs; save failure shows a clear red message. Never crash. |
| Key leaked in logs/UI | Masked entry; never print the key; `test_api_key` messages are generic. |
| Gemini model name unavailable | `test_api_key` classifies 404 as a model error and shows the existing distinct message. |
| TTS speaking during calibration | `feedback.cancel()` before calibration. |
| HUD topmost hides the wizard | `transient`, `-topmost`, `grab_set`, `focus_force`, centered over the HUD. |
| Skipped setup nags every launch | Accepted per decision; the gear is always available to finish setup. |
| NIM selected by an old settings file | `SettingsStore.load()` coerces anything other than Gemini to Gemini. |

---

## 11. Out of scope

- Implementing NVIDIA NIM (still a stub).
- Step 12 hardening pass (mid-run mic unplug/replug, expired keys, etc. — though the
  wizard already handles its own failures).
- Step 13 packaging/pinned requirements/clean-install test.
- Usability study, questionnaire, consent forms, report, slides.
- Webcam/gesture input, MCP servers.
- Conversation memory/context across turns.

---

## 12. Definition of done

- [ ] `core/settings.py` exists with load/save/defaults/validation and no raise paths.
- [ ] `config.py` has `SETTINGS_PATH`, `HOTKEY_ALTERNATIVES`, `SESSION_MODE`.
- [ ] `test_api_key()` returns pass/fail without leaking the key.
- [ ] `StateMachine.reregister_hotkey()` and `is_hotkey_registered()` implemented and
      tested, including rollback.
- [ ] Five-step wizard with explicit pass/fail on every step, skippable with a warning.
- [ ] Settings gear changes key, recalibrates, changes the hotkey live, and shows the
      provider choice (Gemini enabled, NIM disabled).
- [ ] First-run detection by missing key or missing calibration; later launches skip.
- [ ] `--session` skips the wizard, runs the three checks, reports exactly which
      failed, and continues.
- [ ] `run.bat %*` forwards arguments.
- [ ] `pytest -q` green (~205+ tests) with no regressions.
- [ ] `BUILD_PROGRESS.md`, `README.md`, and `STEP11_MANUAL_TESTING.md` updated.
- [ ] One commit: `Step 11: Setup wizard, settings and session mode`.
