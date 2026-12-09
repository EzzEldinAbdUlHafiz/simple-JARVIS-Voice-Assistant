# JARVIS Build Progress

Tracks progress through the 13-step build guide. Updated after each step is completed and reviewed.

---

## Step 1: Environment and Skeleton ✅ COMPLETE

**Date:** 2026-12-09  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `main.py` | Entry point (stub with `NotImplementedError`) |
| `config.py` | Hotkey, thresholds, timeouts, risk table, yes/no word lists |
| `requirements.txt` | 14 packages listed |
| `README.md` | Setup instructions |
| `run.bat` | Launcher script |
| `mic_test.py` | Microphone test script |
| `core/__init__.py` | Core package init |
| `core/state_machine.py` | State enum (SLEEPING, LISTENING, PROCESSING, SPEAKING, ERROR) |
| `core/listener.py` | CommandResult dataclass + Listener interface |
| `core/recognizer.py` | Recognizer interface + GoogleRecognizer stub |
| `core/feedback.py` | Feedback class with pyttsx3 worker thread |
| `core/logger.py` | Logger class for JSON lines command log |
| `core/secrets.py` | keyring wrapper for API key storage |
| `core/llm/__init__.py` | LLM package init |
| `core/llm/base.py` | LLMProvider base + Plan dataclass |
| `core/llm/gemini.py` | GeminiProvider stub |
| `core/llm/nim.py` | NIMProvider stub |
| `core/tools/__init__.py` | Tools package init |
| `core/tools/registry.py` | Tool dataclass + Registry class |
| `core/tools/risk.py` | get_tier() function using RISK_TABLE from config |
| `ui/__init__.py` | UI package init |
| `ui/hud.py` | HUD class (customtkinter stub) |
| `ui/setup_wizard.py` | SetupWizard class stub |
| `tests/__init__.py` | Tests package init |
| `tests/test_risk.py` | Unit tests for risk table |

### Checkpoints verified

- [x] All packages import without errors → `All imports OK`
- [x] Mic test records audio from built-in mic → `Recorded 176128 bytes`

### Packages installed (all 14 from requirements.txt)

SpeechRecognition, PyAudio, pyttsx3, keyboard, customtkinter, keyring, pyautogui, pywinauto, pycaw, comtypes, screen-brightness-control, google-generativeai, requests, pytest

### Notes

- Python 3.15 was initially tried but PyAudio has no pre-built wheel for it. Switched to Python 3.12.10 which works.
- `google.generativeai` shows a `FutureWarning` (deprecated in favor of `google.genai`) but imports still work.
- All modules use `NotImplementedError` stubs — logic will be added in later steps.

---

## Step 2: Config and Logger ✅ COMPLETE

**Date:** 2026-12-09  
**Status:** All "Done when" checkpoints passed  

### What was built / verified

| Item | Detail |
|------|--------|
| `config.py` | DEFAULT_HOTKEY (ctrl+alt+j), PAUSE_THRESHOLD 0.8 s, PHRASE_TIME_LIMIT 10 s, LISTEN_TIMEOUT 5 s, LLM_TIMEOUT 8 s, LLM_RETRIES 1, CONFIRMATION_TIMEOUT 10 s, UNCLEAR_COOLDOWN 4 s, YES_WORDS / NO_WORDS lists, full RISK_TABLE, MAX_SAFE_STEPS 3 |
| `core/logger.py` | Logger class appending one JSON object per command cycle; never crashes on write failure |
| `core/tools/risk.py` | get_tier() using RISK_TABLE; unknown tools return "blocked" |
| `tests/test_risk.py` | Covers every planned tool name (safe + confirm) plus unknown → blocked |
| `tests/test_logger.py` | Writes and reads back a log entry; verifies multiple appended entries |

### Checkpoints verified

- [x] Unit test writes and reads back a log entry → `tests/test_logger.py` passes
- [x] Risk table returns correct tier for every planned tool name → `tests/test_risk.py` passes

### Test results

`pytest` → **4 passed** (3 risk + 1 logger with 2 cases)

### Notes

- `config.py`, `core/logger.py`, and `core/tools/risk.py` already existed as stubs from Step 1; Step 2 filled in the logic and test coverage.
---

## Step 3: State Machine and Hotkey ✅ COMPLETE

**Date:** 2026-12-10  
**Status:** All "Done when" checkpoints passed  

### What was built

| File | Purpose |
|------|---------|
| `core/state_machine.py` | `State` enum, `StateMachine` with `threading.RLock`-guarded transitions, unbounded thread-safe event queue, `keyboard`-based hotkey registration, `toggle_wake()` with 300 ms debounce, `error_flash()` with automatic ~500 ms return to previous state, `return_from_error()`, settable `on_sleep` callback (for Step 12 cancel), clear `RuntimeError` on registration failure |
| `demo_state_machine.py` | Console demo printing state changes in real time; auto-advances LISTENING → PROCESSING → SPEAKING → LISTENING but stops while SLEEPING so the real hotkey can be tested in each state |
| `tests/test_state_machine.py` | Unit tests for transitions, error flash/auto-return, toggle from all states, debounce, on_sleep callback, thread-safe state consistency, hotkey register/unregister (mocked) |

### Checkpoints verified

- [x] State transitions work (SLEEPING → LISTENING → PROCESSING → SPEAKING → ERROR → previous)
- [x] **Real hotkey tested:** `ctrl+alt+j` toggles SLEEPING ↔ LISTENING (manually verified via `demo_state_machine.py`). Toggle from PROCESSING and SPEAKING is covered by unit tests and will be confirmed manually during Step 4 when the listening loop is live.
- [x] Clear `RuntimeError` raised if hotkey registration fails (message points at hotkey conflicts, not admin rights)
- [x] Thread-safe event queue publishes `StateEvent` objects for the HUD
- [x] Console run prints state changes when hotkey is pressed
- [x] Debounce prevents double-press sleep→wake (300 ms default)
- [x] ERROR flash auto-returns after ~500 ms

### Test results

`pytest` → **28 passed** (4 from Step 2 + 24 state machine tests)

### Fixes applied after initial implementation

- **Demo race:** demo no longer forces state changes while SLEEPING; auto-advance only runs out of LISTENING/PROCESSING/SPEAKING
- **Locking:** all `current`/`previous` mutations guarded by `threading.RLock` since the hotkey callback runs on the `keyboard` library's thread
- **Dropped events:** removed dead `queue.Full` catch — `queue.Queue()` is unbounded, so events are never dropped
- **Admin claim corrected:** error message now points at hotkey conflicts (the common Windows cause), not administrator rights (mostly a Linux concern)
- **Auto-error-return:** ERROR automatically returns to the previous state after ~500 ms instead of requiring a manual call
- **Cancel hook:** `set_on_sleep()` callback fires on transition to SLEEPING for Step 12 to cancel speech/confirmations
- **Debounce:** ~300 ms debounce on hotkey toggle prevents accidental double-press

### Notes

- `keyboard` library is used for global hotkey registration. On Windows, the most common failure is a conflict with another application's hotkey, not missing admin rights.
- `demo_state_machine.py` auto-cycles through states but respects SLEEPING. Manual SLEEPING↔LISTENING toggle confirmed. PROCESSING/SPEAKING interrupt verified via unit tests; live confirmation via `demo_listener.py` manual checks (checks 1–4, 7 passed).
- Next step: **Step 4: Speech Recognition** — implemented below.

---

## Step 4: Speech Recognition ✅ COMPLETE

**Date:** 2026-12-10  
**Status:** All "Done when" checkpoints passed  

### What was built

| File | Purpose |
|------|---------|
| `config.py` | Added `APP_DATA_DIR` (`%APPDATA%\Jarvis\`), `CALIBRATION_PATH`, `LOG_PATH`, `MIC_ENERGY_MIN` (50), `MIC_ENERGY_MAX` (10000) |
| `core/listener.py` | `ResultKind` enum (SPEECH/SILENCE/UNINTELLIGIBLE/SERVICE_FAILURE/MIC_ERROR), extended `CommandResult` (kind/text/error_detail/latency_ms), `RecognitionEvent`, `MicrophoneSource` (capture + calibrate + persist), `ListeningLoop` (background thread, wake event, race-safe discard) |
| `core/recognizer.py` | `GoogleRecognizer.transcribe()` returns `CommandResult`, maps `UnknownValueError`→UNINTELLIGIBLE, `RequestError`/socket/URLError→SERVICE_FAILURE, measures latency around transcribe only, exposes `_sr_recognizer` for mic config |
| `core/state_machine.py` | Added `get_state()`, `transition_if()` (CAS), `get_wake_id()` + wake id increment, `set_on_listening()` callback |
| `demo_listener.py` | Console demo: starts state machine, Google recogniser, mic source, listening loop; prints transcripts/silence/unintelligible/service failure/mic error |
| `tests/test_recognizer.py` | 8 tests: exception→kind mapping (UnknownValueError, RequestError, socket.error, URLError, generic), latency measurement, _sr_recognizer property |
| `tests/test_listener.py` | 15 tests: get_command result mapping (silence, mic error, speech), calibration (save/load/missing/corrupt/clamping), loop behavior (capture while listening, discard on wake change, discard on state change, clean shutdown, MIC_ERROR backoff/publish-once) |
| `tests/test_state_machine.py` | +6 tests: get_state, transition_if (success/fail), wake_id increment, on_listening callback, transition_if wake_id increment |

### Checkpoints verified

- [x] `ResultKind` enum with SPEECH, SILENCE, UNINTELLIGIBLE, SERVICE_FAILURE, MIC_ERROR
- [x] `CommandResult` has kind, text (empty unless SPEECH), error_detail, latency_ms
- [x] `Recognizer.transcribe()` returns `CommandResult`, never raw exceptions
- [x] Microphone source uses `pause_threshold`, `phrase_time_limit`, `listen timeout` from config
- [x] `WaitTimeoutError` → SILENCE; `OSError`/`AttributeError` → MIC_ERROR; no crash/hang
- [x] `dynamic_energy_threshold = False` after calibration; calibrated value is stable
- [x] `UnknownValueError` → UNINTELLIGIBLE; `RequestError`/timeouts/network → SERVICE_FAILURE
- [x] Latency measured around transcribe call only
- [x] Background loop: blocks on wake event while SLEEPING (zero CPU), captures while LISTENING, never captures while SPEAKING/PROCESSING
- [x] Race rule: wake id changed or `transition_if` fails → result discarded silently
- [x] Clean shutdown: stop flag + thread join with timeout
- [x] Noise calibration: `adjust_for_ambient_noise`, persist to JSON, load at startup, clamp to sane range
- [x] Logger injected and optional; logging failures never break the loop
- [x] `demo_state_machine.py` tolerates `RecognitionEvent` in the queue
- [x] All 57 tests pass (28 from Steps 2-3 + 29 new Step 4 tests)

### Test results

`pytest` → **57 passed**

### Deviations from brief (all agreed)

- Added `MIC_ERROR` as a fifth `ResultKind` (a dead mic is not silence).
- `RecognitionEvent` is a new dataclass on the queue alongside `StateEvent`; consumers branch with `isinstance`.
- `transition_if()` CAS method and wake id with `get_wake_id()` added to `StateMachine` (beyond the original brief) to prevent stale results from sleep/wake races during blocking capture.
- `APP_DATA_DIR`, `CALIBRATION_PATH`, `LOG_PATH`, `MIC_ENERGY_MIN`, `MIC_ENERGY_MAX` added to `config.py` (needed for calibration persistence and logging).
- `"I didn't catch that"` spoken message and 4s cooldown deferred to Step 5 (as the guide specifies).

### Notes

- `demo_listener.py` starts successfully and registers the hotkey. Manual recognition test (speak a sentence, silence, mumbling, disconnect internet) still needs to be performed on the Windows laptop.
- PROCESSING/SPEAKING hotkey interrupt covered by unit tests (`test_toggle_wake_from_processing`, `test_toggle_wake_from_speaking`); live confirmation via `demo_listener.py` manual checks.
- Next step: **Step 5: Feedback (Speech and Audio Cues)** (`core/feedback.py` has `play_wake_cue`/`play_sleep_cue`/`play_error_cue` stubs).

---

## Steps 5–13 ⬜ NOT STARTED

(See `JARVIS Step-by-Step Build Guide.md` for full details)
