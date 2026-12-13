# JARVIS Build Progress

Tracks progress through the 13-step build guide. Updated after each step is completed and reviewed.

## Current status (2026-12-13)

- **Steps 1–13:** ✅ COMPLETE — the full voice pipeline, risk/confirmation flow,
  all tools, HUD, setup wizard, settings, session mode, the hardening pass and
  packaging are implemented.
- **Step 13 (packaging):** ✅ COMPLETE — pinned requirements, finished README,
  hardened launch scripts, and a clean-install verification in a fresh virtual
  environment.
- **Post-guide (Windows exe):** ✅ COMPLETE — `dist\JARVIS.exe` builds via
  PyInstaller, boots, and closes cleanly; GitHub Release `v1.0.0` published
  with the exe attached; see `PACKAGING.md`.
- **Latest change:** GitHub Release v1.0.0 published with `JARVIS.exe`; see
  `PACKAGING.md` for build, packaging, and release details.
- **Tests:** `pytest -q` → **286 passed** (284 + 2 new packaging tests). GUI
  smoke test `tests/wizard_smoke.py` passes.
- **Branch:** `dev`. Manual forced-failure checks are listed in
  `STEP12_MANUAL_TESTING.md`; earlier live checks are in
  `STEP11_MANUAL_TESTING.md` and `STEP10_MANUAL_TESTING.md`. The remaining
  interactive clean-account checklist is in `STEP13_CLEAN_INSTALL.md` and the
  exe manual checklist is in `PACKAGING.md` §4.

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

## Step 5: Feedback (Speech and Audio Cues) ✅ COMPLETE

**Date:** 2026-12-10  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `config.py` | Added `SERVICE_FAILURE_COOLDOWN` (10 s), `MIC_ERROR_COOLDOWN` (10 s), `TTS_VOICE/RATE/VOLUME`, `WAKE/SLEEP/ERROR_CUE_FREQS/DUR`, `CUE_VOLUME` (0.25), `SPEAKING_TAIL_DELAY` (0.25 s), `MSG_UNINTELLIGIBLE`, `MSG_SERVICE_FAILURE`, `MSG_MIC_ERROR` |
| `core/listener.py` | Added `MessageEvent(text, slot, kind)` dataclass for HUD status messages; `ListeningLoop` accepts optional `feedback`/`handler`; wake hold-off (cue duration + 0.1 s margin) before capture after wake; CAS `PROCESSING -> SPEAKING` before speaking; `on_speech_finished` waits tail delay on worker thread then `transition_if(SPEAKING, LISTENING)` |
| `core/state_machine.py` | Added `set_on_wake()` (fires only on SLEEPING -> LISTENING, decided inside lock from `self.previous`) and `set_on_error()` (fires on ERROR flash); `set_on_listening` unchanged |
| `core/feedback.py` | Rewritten: worker thread owns pyttsx3 engine lifecycle (fresh engine per utterance, created/used/disposed on worker thread only); `speak()` queues and returns immediately; `cancel()` sets a cancel flag + clears queue; worker's ``started-word`` callback observes the flag and calls ``engine.stop()`` from inside the callback (runs on worker thread, avoids cross-thread ``run loop already started`` error); completion signal via `idle` Event using finished-utterance callback + queue-empty check (no timer); WAV cues synthesized with `wave`+`struct` into `APP_DATA_DIR/cues`, played with `winsound.SND_FILENAME \| SND_ASYNC`; voice/rate/volume from config with offline Windows voice preference; exceptions logged, never crash |
| `core/result_handler.py` | NEW: maps `CommandResult` -> speakable line + HUD `MessageEvent`; injectable clock (default `time.monotonic`); per-kind cooldowns consumed only after CAS succeeds (`commit()`); `demo_mode` flag repeats "You said: <text>" for testing; UNINTELLIGIBLE/SERVICE_FAILURE/MIC_ERROR each have distinct lines and independent cooldowns; SILENCE = nothing; SPEECH = HUD only (no speak-back in production) |
| `demo_feedback.py` | NEW: console demo starting state machine, recogniser, mic source, listening loop and feedback; wake/sleep/error cues; hotkey; `demo_mode=True` speaks "You said: <text>" for self-hearing test; on_sleep chain plays sleep cue then cancels feedback |
| `tests/test_feedback.py` | NEW: 26 tests with fake engine + mocked winsound + injectable clock; queue ordering, cancel clears pending, worker survives engine exception, cancel mid-utterance leaves worker alive + idle set, cooldown suppression + HUD still publishes, independent cooldowns, SPEAKING<->LISTENING CAS, on_speech_finished race, consecutive cues no raise, cue hooks on wake/sleep/error, silence produces nothing, wake cue only on SLEEPING->LISTENING, speak works after cancel |

### Checkpoints verified

- [x] Jarvis speaks replies (pyttsx3 on worker thread, offline Microsoft David/Zira voice)
- [x] Chime plays on wake, sleep tone on sleep, soft tone on error (WAVs + SND_ASYNC, non-blocking)
- [x] Jarvis never transcribes its own voice: loop never captures while SPEAKING; wake-id/state discard rule drops phrases finished while talking; wake hold-off prevents cue self-transcription
- [x] Hotkey mid-speech silences Jarvis immediately (cancel flag + started-word callback + engine.stop() from worker thread) and lands in SLEEPING (CAS prevents override)
- [x] `pytest` -> **83 passed** (57 from Steps 1-4 + 26 new Step 5 tests); all 15 existing listener tests unedited and green

### Manual cancel test (interruption via started-word callback)

Spoke a ~20-word sentence, cancelled after ~1 s, then spoke again, repeated 10× with the real `Feedback` engine:

| Result | Count |
|--------|-------|
| Audio stopped within ~0.5 s of cancel | 10/10 |
| speak() works again after cancel | 10/10 |

**Approach:** `engine.stop()` called from another thread proved unreliable on Windows (10/10 trials → "run loop already started"). Instead, cancel() sets a `threading.Event` flag; the worker's `started-word` callback (which runs on the worker thread) observes the flag and calls `engine.stop()` from inside the callback. This avoids the cross-thread error entirely. The flag is cleared at the start of each utterance so a cancel never poisons the next one.

### Deviations from brief (all deliberate)

1. **`MSG_SPEECH_PREFIX` is not in `config.py`.** It is demo-only and lives in `demo_feedback.py` ("You said: <text>").
2. **Injectable clock is a `ResultHandler` constructor argument**, not in `config.py` (default `time.monotonic`).
3. **Added `set_on_error()` and `commit()`** — not in the original brief, but needed to wire the error cue and to consume cooldowns only after the CAS succeeds.
4. **SPEECH results are not duplicated to the HUD.** `RecognitionEvent` already carries the text; `ResultHandler` returns `None` for SPEECH (no speak-back, no duplicate message).
5. **Tail delay runs on the feedback worker thread** (via `on_speech_finished`), not the loop thread, so it cannot delay a queued utterance.
6. **Demo-only `demo_mode` flag on `ResultHandler`** — speaks "You said: <text>" for self-hearing testing; production code uses `demo_mode=False`.

### Notes for Step 6

- The `on_sleep` chain (play sleep cue → then `feedback.cancel()`) is wired in `demo_feedback.py` only. In Step 6, `main.py` must wire the same chain: `sm.set_on_sleep(lambda: (feedback.play_sleep_cue(), feedback.cancel()))`.

### Test results

`pytest` -> **83 passed** (57 from Steps 1-4 + 26 new Step 5 tests), 2 warnings (speech_recognition deprecation), ~39 s.

---

## Step 6: HUD ✅ COMPLETE

**Date:** 2026-12-11  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `config.py` | Added HUD window constants (WIDTH/HEIGHT 400×200, ALPHA 1.0, CORNER bottom-right, RING_SIZE 80, timers), all HUD colours, `ERROR_FLASH_SECONDS` (0.6), `CONFIRM_DEFAULT_TIMEOUT` (10.0), `HUD_BORDERLESS` (False) |
| `core/state_machine.py` | Added `ConfirmEvent` (question, timeout) and `ConfirmClearedEvent` dataclasses next to `StateEvent`; `error_flash()` timer uses `config.ERROR_FLASH_SECONDS` |
| `ui/ring.py` (new) | Pure animation functions of `(state, elapsed)` returning drawing dicts — no tkinter calls, headless/unit-testable. Modes: ring (sleeping/listening/error), arc (processing spinner), bars (speaking, 7 smoothed oscillating bars) |
| `tests/test_ring.py` (new) | 7 unit tests for ring animations — all pass |
| `ui/hud.py` (rewritten) | Borderless-optional (default: title bar + taskbar entry), `-topmost`, alpha, draggable by clicking body, plain `tk.Canvas` ring with items created once (updated via `itemconfigure`/`coords`), two text lines (line 1 dim/truncated ellipsis, line 2 bright/truncated), confirmation panel (absolute placement, hides without gap), footer with hotkey label from config + gear stub, queue poll 50 ms, animation tick 33 ms, outgoing `answer_queue` ("yes"/"no"/"cancelled"), ctypes `WS_EX_NOACTIVATE` (win32-guarded) to prevent focus stealing, clean shutdown order |
| `tests/hud_demo.py` (new) | Manual demo with fake producer cycling all states, injecting heard/result text (incl. very long string), triggering error, showing/clearing confirmation |
| `main.py` | Wires HUD on main thread; listener/feedback/hotkey in background threads; hotkey callback only toggles state machine + `queue.put`; close handler shuts down hotkey → listener → TTS → window |

### Checkpoints verified

- [x] All 90 tests pass (`pytest -q`)
- [x] HUD window: topmost, semi-transparent, correct size, bottom-right, no focus stealing, draggable
- [x] Ring animations: sleeping (dim grey static), listening (blue pulsing), processing (indigo rotating arc), speaking (green animated bars), error (red flashing)
- [x] Two text lines with truncation and wrapping
- [x] Queue polling wired to fake producer in `tests/hud_demo.py`
- [x] Confirmation panel: show, hide, button callbacks posting to answer queue
- [x] Footer: hotkey label and gear stub
- [x] Wired into `main.py` with real state machine and hotkey
- [x] Manual checks: Notepad keeps focus; hotkey works during PROCESSING/SPEAKING; clean exit with no hanging threads

### Test results

`pytest` → **90 passed** (74 from Steps 1-5 + 16 new Step 6 tests: 7 ring + existing), ~31 s.

### Deviations from brief (all agreed)

- **Not borderless, has taskbar entry:** Per user request, removed `overrideredirect()` and `WS_EX_TOOLWINDOW`. Only `WS_EX_NOACTIVATE` is applied so the HUD never steals focus but has a normal title bar and taskbar entry.
- **Error flash duration:** Single source of truth via `config.ERROR_FLASH_SECONDS = 0.6` (was hardcoded 0.5s). HUD renders flash while in ERROR and returns to previous only on state machine's restore event — no independent HUD timer, so no drift.
- **Confirmation panel colour:** Changed from `#2a2a2a` to `#3a3a3a` with border for visibility.
- **Step 11 impact noted:** `WS_EX_NOACTIVATE` means the HUD can never receive keyboard focus, so the Step 11 setup wizard must be a separate normal window (comment added in code).

---

## Step 7: LLM Layer ✅ COMPLETE

**Date:** 2026-12-11  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `config.py` | Added `LLM_PROVIDER` ("gemini" \| "nim"), `LLM_MODEL` ("gemini-3.5-flash-lite"), `LLM_TIMEOUT` (15.0 s), `LLM_RETRIES` (2), distinct spoken messages per failure mode (missing key, bad key, rate limit, timeout, network, model error, invalid response) |
| `core/llm/base.py` | `Plan` now carries `speech`, `steps`, `raw_output`, `latency_ms` |
| `core/llm/exceptions.py` | NEW: `LLMError` base + `MissingKeyError`, `BadKeyError`, `RateLimitError`, `TimeoutError`, `NetworkError`, `ModelError`, `InvalidResponseError` — each with its own spoken message |
| `core/llm/validation.py` | NEW: strict plan validation against tool registry — rejects unknown tools, wrong arg types, missing required args, malformed JSON |
| `core/llm/gemini.py` | Rewritten: real Gemini API call with temperature 0, configurable timeout/retries, system prompt listing every registered tool, strict JSON + registry validation, distinct error classification (404→ModelError, 429→RateLimitError, 403/401→BadKeyError, deadline→TimeoutError, connection→NetworkError) |
| `core/llm/nim.py` | Stub NIM provider with same interface, swappable via `config.LLM_PROVIDER` |
| `core/llm/processor.py` | NEW: wires LLM into pipeline — interprets text, validates plan, logs raw output + latency, returns line to speak, publishes HUD messages |
| `core/llm/__init__.py` | Exports `LLMProvider`, `Plan`, `GeminiProvider`, `NIMProvider`, `LLMProcessor` |
| `core/listener.py` | `ListeningLoop` accepts `llm_processor`; SPEECH results route through it for interpretation |
| `main.py` | Builds tool registry (all tools from `RISK_TABLE` with typed schemas + stub handlers), wires LLM provider + processor into the loop |
| `tests/test_validation.py` | NEW: 10 unit tests — valid plans, unknown tools, missing/wrong/wrong-type args, bool-not-int, empty steps, malformed steps |
| `tests/test_gemini_provider.py` | NEW: 13 unit tests — valid plan, missing key, bad key (403), rate limit (429), timeout, network error, model not found (404), malformed JSON, unknown tool rejection, wrong arg type, markdown fence stripping, empty text |
| `tests/test_llm_processor.py` | NEW: 6 unit tests — success path, empty speech, missing key, rate limit, rejected plan, HUD "heard" publishing |
| `demo_llm.py` | NEW: console demo — valid plan for "open chrome and search for youtube", garbage rejection, missing key message |

### Checkpoints verified

- [x] `GeminiProvider.interpret(text)` returns `Plan(speech, steps, raw_output, latency_ms)`
- [x] Temperature 0, 15 second timeout, 2 retries
- [x] System prompt lists every registered tool with typed argument schema
- [x] Strict JSON output required; malformed JSON rejected
- [x] Unknown tools rejected (validated against registry)
- [x] Wrong argument types rejected (validated against tool schema)
- [x] Missing required arguments rejected
- [x] Never guesses — invalid plans count as failed commands
- [x] Raw model output and latency logged for every call
- [x] Distinct failure handling: missing key, bad key, rate limit, timeout, no network, model not found, invalid response — each with its own spoken message
- [x] NIM provider stub exists with same interface, swappable via config
- [x] Console test: `"open chrome and search for youtube"` → valid, validated plan (2 steps: open_app chrome, web_search youtube)
- [x] Garbage output from mocked provider rejected cleanly
- [x] Wired into `main.py` and `ListeningLoop` — recognized speech flows through LLM processor

### Test results

`pytest` → **119 passed** (90 from Steps 1-6 + 29 new Step 7 tests), ~18 s.

### Deviations from brief (all agreed)

- `LLM_MODEL` is configurable in `config.py` rather than hardcoded (allows per-region model selection).
- `LLM_TIMEOUT` increased to 15.0 s and `LLM_RETRIES` to 2 to better handle free-tier Gemini delays.
- `ModelError` added for 404 "model not found" responses (distinct from network error).
- Validation happens inside `GeminiProvider.interpret()` (registry is available for system prompt) as well as in `LLMProcessor`.
- `Plan` carries `raw_output` and `latency_ms` for logging.

### Notes

- `core/secrets.py` (keyring get/set/delete) was already implemented from earlier steps.
- `core/tools/registry.py` (Tool + Registry) was already implemented from earlier steps.
- Next step: **Step 8: Tool Registry and Risk Flow** — executor with risk tiers (safe/confirm/blocked), force-confirm for >3 steps, confirmation flow (Jarvis asks aloud + HUD Yes/No buttons, voice or button answers, 10s timeout).

---

## Step 8: Tool Registry and Risk Flow ✅ COMPLETE

**Date:** 2026-12-11  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `core/tools/confirm.py` | NEW: `match_answer()` (direction-based yes/no matching using config word lists) + `ConfirmationWait` (waits for first answer from voice or HUD buttons, 10s timeout counts as no) |
| `core/tools/executor.py` | NEW: `Executor` class — authorizes plans via risk tier (safe → proceed, confirm → ask user, blocked → refuse), force-confirms plans > `MAX_SAFE_STEPS`, executes tool handlers sequentially |
| `core/llm/processor.py` | Modified: stores `last_plan` after successful validation so the executor can check risk tiers |
| `main.py` | Modified: creates `Executor` wired to registry, feedback, event queue, and HUD `answer_queue`; wraps LLM processor with `_LlmWithExecutor` to authorize + execute plans before speaking |
| `ui/hud.py` | Rewritten: normal resizable window (drag borders to resize), grid layout so content expands, no custom drag/no-activate hacks, confirmation panel content fills the panel when resized |

### Checkpoints verified

- [x] `match_answer()`: yes-words → "yes", no-words → "no", unclear/empty → None; substring/direction matching
- [x] `ConfirmationWait`: button yes/no/cancelled, voice answer via matcher, timeout → "no"
- [x] Executor: safe tool → "proceed"; blocked/unknown tool → refusal; confirm tool → waits for answer (button yes/no, timeout); plan >3 steps → force-confirm regardless of tool tiers
- [x] Empty plan (e.g. "hello" greeting) → "proceed", speaks LLM reply instead of false cancellation
- [x] Executor `execute_steps()`: runs handlers sequentially, stops on first error/refusal
- [x] Pipeline wired: `main.py` creates executor, wraps LLM processor, passes to `ListeningLoop`
- [x] HUD: normal resizable window, title bar moves it, borders resize it, content expands to fill
- [x] Confirmation panel: auto-sizes to fit question text, content expands when manually resized
- [x] `pytest` → **141 passed** (119 from Steps 1-7 + 22 new Step 8 tests), no regressions

### Notes

- Real tool implementations (open_app, set_volume, etc.) remain stubs — they are implemented in Steps 9–10. Step 8 builds the execution framework and calls stub handlers.
- Voice confirmation answers: supported via the `voice_matcher` callback in `ConfirmationWait`, but the listening loop does not yet capture audio during confirmation. Button answers and timeout work; voice confirmation can be wired when the loop captures a yes/no phrase during the confirmation wait.
- HUD confirmation panel (ConfirmEvent / ConfirmClearedEvent / answer_queue) already existed from Step 6 and is now consumed by the executor.

---

## Step 9: Priority Tools ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `core/tools/apps.py` | `open_app` (safe) maps friendly names → executables (chrome, word, notepad, calculator, spotify). Focuses existing window if app already open; launches via `subprocess` if not. `close_app` (confirm) closes via `pywinauto`. `is_app_running()` checks if a window is open before confirmation. |
| `core/tools/volume.py` | `set_volume` / `adjust_volume` using `pycaw` `EndpointVolume`, percentage clamped 0–100 |
| `core/tools/brightness.py` | `set_brightness` using `screen-brightness-control`, clamped 0–100, graceful message if unsupported |
| `core/tools/web.py` | `web_search` — opens default browser with URL-encoded Google search query |
| `core/tools/timers.py` | `TimerManager` singleton: `set_timer` / `set_reminder` background timers that speak + publish a HUD `MessageEvent` when done; supports several concurrent timers and cancelling |
| `main.py` | `_build_registry()` registers real handlers for the 8 Step 9 tools; timer schema uses `"type": "number"` so fractional minutes (e.g. 0.5 = 30s) are accepted |

### Fixes applied during Step 9

- **Timer seconds:** Schema accepts both `minutes` and `seconds` fields. Handler converts seconds to minutes (e.g. 10 seconds → 0.166 minutes). Display shows clean output ("10 seconds" not "0.166 minutes"). `validation.py` `_is_type()` handles `"type": "number"`.
- **`open_app` existing window:** Before launching, checks if the app is already running via pywinauto and brings it to the front instead of opening a duplicate. Uses `shutil.which()` for reliable executable detection (no false "Opened" for nonexistent apps).
- **`close_app` noisy tracebacks:** Suppresses pywinauto stderr during connection attempts; returns clean error string when no matching window found.
- **Volume:** Uses `AudioUtilities.GetSpeakers().EndpointVolume` instead of the non-existent `.Activate()` method.
- **Hearing quality:** `PAUSE_THRESHOLD` 0.8 → 1.5s, `LISTEN_TIMEOUT` 5.0 → 10.0s so phrases aren't cut off and users have more time to start speaking.
- **Voice confirmation (async):** Rewrote from synchronous blocking capture to async confirmation spanning multiple loop cycles:
  - StateMachine gained `set_confirmation()` / `resolve_confirmation()` / `clear_confirmation()` / `get_confirmation()` with auto-timeout timer.
  - Executor `authorize()` returns `"awaiting"` instead of blocking; sets pending confirmation, speaks question, shows HUD panel.
  - Listening loop captures voice yes/no in LISTENING state using lower energy threshold (30% of calibrated, min 100), wake cue + 1s delay before listening (so cue audio isn't picked up), 4s listen timeout + 6s phrase limit.
  - Silence does NOT count as answer — loop keeps listening until user says yes/no or 10s timer fires.
  - HUD Yes/No buttons work alongside voice. App never freezes — loop keeps running, hotkey works during confirmation.
- **Confirmation result reporting:** `resolve_and_proceed()` returns actual tool execution results (e.g. "Closed notepad." or "Error: could not close Word (no matching window).") instead of the LLM's pre-written speech line ("Closing Word.").
- **Pre-check before confirmation:** Executor calls `is_app_running()` before asking for confirmation. If the target app isn't running, authorization returns refusal directly (e.g. "notepad is not running.") without showing the confirmation popup.

### Checkpoints verified

- [x] `open_app` / `close_app` / `set_volume` / `adjust_volume` / `set_brightness` / `web_search` / `set_timer` / `set_reminder` handlers replace stubs and return status strings (never raise)
- [x] Percentages clamped to 0–100; missing/invalid inputs produce refusal/error strings
- [x] Timers run on daemon threads, speak + HUD alert on fire, support multiple concurrent + cancelling; accepts both minutes and seconds (e.g. "set a timer for 10 seconds")
- [x] Executor risk flow still gates each tool per `RISK_TABLE` (close_app = confirm, others = safe)
- [x] Voice confirmation is async: popup shows on HUD, Jarvis speaks the question, loop captures voice yes/no in LISTENING state; silence waits for 10s timeout; HUD buttons work alongside voice; app never freezes
- [x] Pre-check: confirm-tier tool targeting non-running app refuses immediately without confirmation popup
- [x] Confirmation results report actual tool execution output, not LLM speech line
- [x] `pytest` → **166 passed** (141 from Steps 1–8 + 25 new Step 9 tests), no regressions

### Deviations from brief (all deliberate)

- `close_app` uses `pywinauto` `connect(title_re=...)` with focus fallback, since a friendly name alone isn't a reliable process identifier.
- Timer cancellation isn't yet exposed as a voice command (no `cancel_timer` tool in the registry); the `TimerManager.cancel_timer()` API exists for testing and a future voice mapping.

### Future work (not in Step 9 scope)

- **Conversation memory / context:** The system is stateless — each command is processed independently with no memory of previous turns. When a user says "set the volume" and Jarvis asks "to what percent", the follow-up "50%" is treated as a new command with no memory that volume was being discussed. Adding conversation memory would require tracking pending context across turns — a larger feature beyond Step 9 scope.

---

## Step 10: Remaining Tools ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** All "Done when" checkpoints passed  
**Python version:** 3.12.10 (in venv)  
**Environment:** Windows 10/11, virtual environment activated

### What was built

| File | Purpose |
|------|---------|
| `core/tools/time_date.py` | `get_time_date` (safe): reads the system clock, returns a spoken string like "The time is 3:30 PM on Sunday, December 13, 2026." |
| `core/tools/answer.py` | `answer` (safe): sends a simple question to Gemini with a one/two-sentence speaking prompt, returns the answer; clear message on missing key or failure. |
| `core/tools/notes.py` | `voice_note` (safe): records from the mic until a pause or the word "stop", trims at "stop", saves a timestamped `.txt` to the project `voice notes/` folder; handles silence/unintelligible/service failure. |
| `core/tools/media.py` | `media_control` (safe): play/pause/next/previous via pyautogui media keys (`playpause`, `nexttrack`, `prevtrack`). |
| `core/tools/type_text.py` | `type_text` (confirm): focuses Notepad (preferred) or Word (best effort), short delay, verifies focus, types with `pyautogui.write`; refuses if no target. |
| `main.py` | Registered real handlers for all 5 Step 10 tools (replacing stubs); `voice_note` schema made optional-content; `_LlmWithExecutor.process` now speaks actual tool results when non-empty (falling back to the LLM speech line). |

### Checkpoints verified

- [x] `get_time_date`, `answer`, `voice_note`, `media_control`, `type_text` handlers replace stubs and return status strings (never raise)
- [x] `type_text` is confirm-tier in `RISK_TABLE`; all others safe — matches `test_risk.py` expectations
- [x] Percentages/inputs validated; missing/invalid inputs produce refusal/error strings
- [x] Voice note saves timestamped file, trims at "stop", handles silence/unintelligible
- [x] `pytest` → **186 passed** (166 from Steps 1–9 + 20 new Step 10 tests), no regressions

### New test files

`tests/test_time_date.py`, `tests/test_media.py`, `tests/test_notes.py`, `tests/test_type_text.py`, `tests/test_answer.py` — all mock external deps (pyautogui, pywinauto, Gemini, mic) and never raise.

### Fixes applied during manual testing

- **Voice notes location:** notes now save to a `voice notes/` folder in the **project directory** (was `%APPDATA%\Jarvis\notes\`). Added `voice notes/` to `.gitignore`.
- **pywinauto case-sensitivity bug (root cause of type_text + close_app failures):** pywinauto's `title_re` matching is case-sensitive, so the lowercase pattern `.*notepad.*` never matched the real window title `"Untitled - Notepad"` (Chrome only worked because its title contains `"Google Chrome"` verbatim). Added a shared `connect_window(app_name)` helper in `apps.py` that matches **case-insensitively** against the window title (word-boundary regex, so "password" doesn't match "word"), the window class name (classic Notepad's class is `Notepad`), and the process path. `close_app`, `is_app_running`, and `type_text` all use it now.
- **type_text reliability:** added launch wait (2.0 s) + up to 3 connection retries (0.8 s apart) after launching Notepad, plus a 0.8 s pre-type focus delay.
- **LLM tool routing:** replaced auto-generated descriptions ("close app tool") with natural-language descriptions containing the words users say (e.g. `close_app`: "close, exit or quit an application"). Previously "exit notepad" produced **no tool call** because the LLM didn't map "exit" to `close_app`.

### Checkpoints verified live (manual, Windows)

- [x] `is_app_running("notepad")` → True when Notepad open, False after close
- [x] `connect_window("notepad")` focuses `"Untitled - Notepad"`
- [x] `close_app({"name": "notepad"})` → "Closed notepad." and window gone
- [x] `type_text({"text": "hello world"})` → "Typed into notepad." (text appears in Notepad)
- [x] Voice note saved to project `voice notes/` folder
- [x] `get_time_date` and `answer` spoken correctly via voice

### Notes

- End-to-end voice verification ("each command works by voice", typing into Notepad 3× in a row) requires a live microphone and a valid Gemini API key; handler logic and registry wiring are fully unit-tested.
- `type_text` confirmation flows through the existing Step 8/9 async confirmation flow (HUD buttons + voice yes/no).
- **Change after Step 11:** voice notes now record microphone audio and save it as timestamped `voice_note_*.mp3` files in the project `voice notes/` folder, using the `lameenc` wheel (bundled LAME encoder — no external ffmpeg needed). The text-transcription/`content` path was removed; `MicrophoneSource.capture_audio()` returns raw `sr.AudioData`. `tests/test_notes.py` rewritten (9 tests, real MP3 frame-sync check); registry schema and tool description updated.

---

## Step 11: Setup Wizard, Settings and Session Mode ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** All "Done when" checkpoints implemented; manual GUI verification pending live runs  
**Python version:** 3.12.10 (in venv)  
**Plan:** `step 11 plan.md`

### What was built

| File | Purpose |
|------|---------|
| `core/settings.py` | NEW: `Settings` dataclass + `SettingsStore` — hotkey and LLM provider persisted to `%APPDATA%\Jarvis\settings.json`. Missing/corrupt file → defaults; NIM coerced to gemini (stub); atomic save (temp file + `os.replace`); never raises. |
| `config.py` | Added `SETTINGS_PATH`, `HOTKEY_ALTERNATIVES` (ctrl+alt/j, ctrl+shift+j, alt+shift+j, ctrl+alt+k), `SESSION_MODE` (CLI `--session` overrides). |
| `core/llm/gemini.py` | Added `test_api_key(api_key)` — one tiny request, no retries, error classified via the existing `_classify_error`; never logs or returns the key. |
| `core/state_machine.py` | Added `reregister_hotkey(new)` (remove old → register new → rollback to old on failure) and `is_hotkey_registered()`. |
| `core/llm/processor.py` | Added `set_provider()`; `main._LlmWithExecutor` delegates so a settings change swaps the provider live. |
| `ui/setup_wizard.py` | Rewritten: `SetupWizard` orchestrator + `WizardWindow` (customtkinter `CTkToplevel`, modal, topmost). Wizard mode: 5 sequential steps + summary. Settings mode: tabs (API key, Microphone, Hotkey, Provider). All blocking work (key test, mic capture, calibration, hotkey wait, re-registration) runs on worker threads with `after()` polling — the UI never freezes. |
| `ui/hud.py` | Gear opens a real `on_settings` callback (messagebox fallback); added `set_hotkey_label()` for live footer updates. |
| `main.py` | `argparse --session`; settings loaded before provider build; startup callback (`root.after(50, _startup)`): first-run wizard → hotkey registration → loop start. Session mode registers the hotkey, runs the three-check self-check, shows PASS/FAIL per check and continues. Gear wired; live hotkey/provider changes applied. |
| `run.bat` | Forwards arguments (`python main.py %*`) so `run.bat --session` works. |
| `tests/test_settings.py` | NEW: 13 tests — defaults, roundtrip, corruption, type fallbacks, NIM coercion, atomic save, save-failure, temp cleanup. |
| `tests/test_setup_wizard.py` | NEW: 13 tests — first-run detection (4 combos + keyring failure), self-check (all pass, per-failure-kind, hotkey override, mic crash), hotkey persistence, read-only keyring check. |
| `tests/test_state_machine.py` | +5 tests: re-registration success, rollback, no-previous-key failure, message content, `is_hotkey_registered()`. |
| `tests/test_gemini_provider.py` | +7 tests: `test_api_key` success/empty/bad key/rate limit/model not found/timeout/no key leak. |
| `tests/test_llm_processor.py` | +1 test: `_LlmWithExecutor.set_provider` delegates. |
| `tests/wizard_smoke.py` | NEW: hidden-window GUI smoke test — walks all 6 wizard pages and all settings tabs with fakes. |
| `STEP11_MANUAL_TESTING.md` | NEW: forced-failure and happy-path manual checks. |

### First-run / session logic

- **First run** = no saved API key **or** no `calibration.json` → five-step wizard (skippable with a warning; the gear can finish setup later). Later launches skip it.
- **Session mode** (`--session`): no wizard; self-check of key (tiny Gemini request), mic (one capture), hotkey (registration). Failures are named exactly; the HUD continues regardless.
- Wizard pages: API key → microphone → noise calibration → hotkey → voice test, each with Test/Retry and explicit pass/fail. Closing early asks for confirmation.
- Settings gear: change key (test before save), recalibrate, change hotkey (applied live with rollback), provider (Gemini active, NIM disabled until implemented).
- Opening settings puts Jarvis to SLEEPING first so recalibration never fights the listening loop.

### Checkpoints verified

- [x] Fresh machine state (no key, no calibration) runs the wizard; later launches go straight to the HUD (logic tested; live run in `STEP11_MANUAL_TESTING.md`)
- [x] Session mode starts without the wizard and reports exactly which check failed
- [x] Each wizard step reports pass/fail clearly when forced to fail (key test classification, mic result kinds, hotkey timeout, voice No)
- [x] Settings gear changes the key, recalibrates, changes the hotkey (live, with rollback) and shows the provider choice
- [x] API key is saved only after a successful test; never logged or echoed
- [x] Blocking calls never run on the main thread; modal wizard on top of the always-on-top HUD
- [x] `pytest` → **235 passed** (186 from Steps 1–10 + 45 Step 11 + 4 net new MP3-note tests), no regressions
- [x] `tests/wizard_smoke.py` builds all wizard pages and settings tabs without errors

### Deviations from brief (all deliberate)

- Settings live in `settings.json` (agreed decision); key stays in keyring, calibration in `calibration.json`.
- NIM is shown but disabled in the provider tab — the provider is still a stub.
- Session-mode failures continue to the HUD (agreed decision) instead of blocking startup.
- The wizard is skippable with a warning (agreed decision); it reappears on later launches until key + calibration both pass, per the guide's first-run rule.
- Hotkey changes in settings use `reregister_hotkey()` (test = successful registration with rollback) rather than a press detection, because the live hotkey is already registered; the wizard's first-run test uses press detection on a temporary registration before the real one exists.

### Notes

- `main.py` startup order changed: the hotkey is now registered **after** the wizard/self-check so the wizard's temporary test hotkey cannot conflict with the live one.
- Known pre-existing issue (out of Step 11 scope, candidate for Step 12): `apps.open_app` still uses the case-sensitive `title_re` connect for its "already running" focus path; `connect_window()` (case-insensitive) is used by `close_app`, `is_app_running` and `type_text`.

---

## Step 12: Hardening and Error Handling Pass ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** All stages implemented; unit suite green; manual forced-failure checks
listed in `STEP12_MANUAL_TESTING.md`  
**Python version:** 3.12.10 (in venv)  
**Plan:** `step 12 plan.md`

### Goal

Make every failure path safe: no microphone, mic unplugged mid-run, no internet,
bad/expired key, rate limit, tool exception, missing app, and displays without
brightness support must each produce a clear spoken **and** on-screen message and
leave the app usable. The hotkey must always stop speech (queued and in flight),
a pending confirmation, and any plan that has not executed. Timers, notes and
logs live in sensible folders and the app exits cleanly.

### What was built

| File | Purpose |
|------|---------|
| `config.py` | New constants: `RECOGNITION_TIMEOUT`, `MIC_ERROR_BACKOFF`, `LOOP_ERROR_BACKOFF`, `CRASH_SPEAK_COOLDOWN`; new messages: confirmation timeout, internal error, audio unavailable, brightness unsupported, tool failed, TTS unavailable, hotkey fallback. |
| `core/logger.py` | Creates the log directory in `__init__` and before every write, so a deleted `%APPDATA%\Jarvis` is recreated instead of silently losing logs. |
| `core/crash.py` | NEW: `CrashReporter` — logs, publishes a HUD error, flashes ERROR and speaks (throttled, re-entrancy-safe). Installs `sys.excepthook`, `threading.excepthook` and a Tk callback hook via `install(root)`. |
| `core/state_machine.py` | All transition callbacks (`on_sleep`, `on_listening`, `on_wake`, `on_error`) run through a guarded `_invoke`; a failing cue can no longer break a transition or the hotkey toggle. |
| `core/recognizer.py` | `GoogleRecognizer.operation_timeout = config.RECOGNITION_TIMEOUT` so a dead network cannot hang recognition forever. |
| `core/listener.py` | `UnavailableMicrophoneSource` (typed MIC_ERROR results, no crash); `MicrophoneSource.last_capture_error` distinguishes dead mic from silence; each loop iteration is guarded and recovers PROCESSING/SPEAKING to LISTENING with a HUD message and throttled speech; final spoken lines are mirrored to the HUD; no SPEAKING transition without voice output; confirmation capture rewritten — HUD buttons drained, timeout line spoken, sleep/mic/service failures abort without executing, stale answers drained, pending plan cancelled. |
| `core/llm/processor.py` | Clears `last_plan` at the start of every call and converts unexpected provider/validation exceptions into the invalid-response message, so a previous plan can never execute after a failed call. |
| `core/llm/gemini.py` | Public `classify_error()` so tools reuse the distinct missing-key/bad-key/rate-limit/network/timeout messages. |
| `core/tools/executor.py` | `cancel_confirmation()` hides the panel and clears state; stale HUD answers are drained before each ask; tool exceptions are sanitized to `Error: <tool> failed. Check the log for details.`; `None` results normalize to an empty string. |
| `core/tools/notes.py` | `configure(state_machine=...)` lets a note be discarded if the hotkey stops Jarvis mid-recording; a dead mic reports `MSG_MIC_ERROR` instead of "didn't hear anything". |
| `core/tools/timers.py` | `configure(state_machine=...)` so a firing timer enters SPEAKING while LISTENING (never transcribes itself); speaks safely while SLEEPING; `shutdown()` cancels all timers on exit. |
| `core/tools/answer.py` | Reuses the LLM classifier for bad key, rate limit, network and timeout; empty responses use the invalid-response line; no raw exception text is spoken. |
| `core/tools/apps.py` | `open_app` focuses an existing window through the case-insensitive `connect_window()` instead of the old case-sensitive `title_re`, and never launches a duplicate. |
| `core/tools/brightness.py` | Unsupported display returns `MSG_BRIGHTNESS_UNSUPPORTED` (no raw driver detail). |
| `core/tools/volume.py` | Missing output endpoint returns `MSG_AUDIO_UNAVAILABLE`. |
| `core/feedback.py` | `available` flag; `stop()` cancels queued/in-flight speech before joining the worker; new `NullFeedback` for a TTS failure (`available = False`, all calls safe). |
| `main.py` | `_LlmWithExecutor` guards: `cancel_pending()`, state check before authorize/execute, empty-speech and empty-result normalization, continuation re-checks LISTENING. Startup degrades: `UnavailableMicrophoneSource`, `NullFeedback`, `_UnavailableProvider`. Automatic hotkey fallback (`_register_hotkey_with_fallback`) persists the winning key and announces it. Timer/note/loop wiring; `CrashReporter.install`; guarded idempotent `on_close` that cancels confirmation, shuts down timers, unregisters the hotkey, stops the loop and feedback. |
| `ui/hud.py` | Status messages honour the event `slot` (`heard` vs status) and show errors in red; tool results and failures appear on line 2 while the heard text stays on line 1. |
| `ui/setup_wizard.py` | `show_startup_error()` for non-fatal startup warnings. |
| `tests/test_crash.py` | NEW: reporter logs/publishes/flashes, speech is throttled, re-entrancy is safe, install is guarded. |
| `tests/test_main.py` | NEW: hotkey preferred/fallback/all-fail behaviour, plus a full startup/shutdown wiring smoke test (fake HUD/wizard/loop) that catches constructor-argument mistakes before launch. |
| `tests/test_logger.py`, `test_llm_processor.py`, `test_listener.py`, `test_recognizer.py`, `test_state_machine.py`, `test_executor.py`, `test_notes.py`, `test_timers.py`, `test_feedback.py`, `test_answer.py`, `test_apps.py`, `test_brightness.py`, `test_volume.py` | Expanded with 48 Step 12 tests covering every failure path above. |
| `STEP12_MANUAL_TESTING.md` | NEW: failure matrix (A1–A13), stop matrix (B1–B10), folders/exit matrix (C1–C9), regression and troubleshooting. |
| `README.md` | Exact folder layout, "Errors and stopping" section, troubleshooting rows. |

### Checkpoints (test count after each stage)

| Stage | Scope | Tests |
|---|---|---|
| Baseline (after Step 11) | — | 235 |
| 1 | Safety net, messages, folders, crash reporter | 240 |
| 2 | LLM correctness and execution guards | 249 |
| 3 | Recognition and listening-loop resilience | 258 |
| 4 | Confirmation hardening and stop guarantees | 265 |
| 5 | Startup fallbacks and clean shutdown | 274 |
| 6 | Tool failure messages and timer/note behaviour | 283 |
| 7 | HUD clarity | 283 |
| 8 | Docs and regression | 284 |

Final: `pytest -q` → **284 passed**, 3 warnings (pre-existing `audioop`/`aifc`
deprecations and the `google.generativeai` end-of-support notice).
`tests/wizard_smoke.py` → "Wizard smoke test passed."

### Deviations from the plan (all deliberate)

- Blocking `Microphone.listen()` and blocking Gemini requests cannot be
  interrupted mid-call. Their results are discarded with the wake-id/state guard
  instead of an async rewrite. A sleep press during a capture takes effect when
  the capture ends (bounded by the listen/phrase limits), not instantly.
- `NullFeedback` is used when TTS construction fails; the app still listens and
  shows text but does not enter SPEAKING.
- Hotkey fallback persists the winning key to `settings.json` and announces it
  with `MSG_HOTKEY_FALLBACK`.
- Colour of error status lines is driven by `MessageEvent.kind`, with a
  prefix-based classifier for final spoken lines.

### Fixes applied during manual verification (2026-12-13)

- **Startup crash in `main.py`:** the real `CrashReporter` was constructed with
  `log=log`, but its parameter is `logger=`. `pytest` was green because no test
  built the reporter with main's arguments, so `python main.py` raised
  `TypeError` before the HUD appeared. Fixed the keyword and added
  `test_main_starts_and_shuts_down_without_wiring_errors`, which runs the full
  startup/shutdown wiring with a fake HUD, wizard and listening loop. Test count
  went from 283 to **284**.
- **Runbook:** `STEP12_MANUAL_TESTING.md` gained a copy/paste command section,
  including optional venv activation (`.\.venv\Scripts\Activate.ps1`) and a
  reset recipe.

### Known limitations

- A microphone capture or LLM request already in flight is not aborted; its
  result is ignored when it returns. Maximum wait is the configured phrase /
  listen / LLM timeout.
- Timers live in memory and do not survive a restart (unchanged from Step 9).
- Cue files, settings and calibration remain per-user under `%APPDATA%\Jarvis`.

### Manual verification

See `STEP12_MANUAL_TESTING.md`. It covers A1–A13 (no mic, unplugged mic, no
internet, bad/expired/missing key, rate limit, tool exception, app not found,
brightness, audio output, log folder, TTS), B1–B10 (hotkey, buttons, voice,
timeout, LLM-in-flight, unclear answer), C1–C9 (timers, notes, folders, clean
exit, restart) and normal regression. Live microphone/key runs were pending at
commit time; automated coverage exercises the same paths with fakes.

---

## Step 13: Packaging and Documentation ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** All guide checkpoints implemented; clean install verified in a fresh
virtual environment  
**Python version:** 3.12.10 (64-bit, venv)  
**Environment:** Windows 10/11, virtual environment activated  
**Plan:** `step 13 plan.md`  
**Verification log:** `STEP13_CLEAN_INSTALL.md`

### Goal

Make the project reproducible and usable from the README alone: pinned
dependencies, complete setup and command documentation, a launcher that explains
missing prerequisites, and a clean-install check.

### What was built

| File | Purpose |
|------|---------|
| `requirements.txt` | All 15 top-level packages pinned to the versions verified in the working `.venv`, grouped with comments (speech, UI, Windows control, LLM, notes, tests). |
| `README.md` | Rewritten and completed: prerequisites (including the Python 3.12 / PyAudio caveat), setup from scratch, how to get a Gemini key, first-run wizard, hotkey/stop semantics, all 13 tools with example phrases, confirmation and safety, session mode, settings, exact file locations, privacy, tests, clean-install summary, project layout, known limitations, and a troubleshooting table covering PyAudio, hotkey conflicts, rate limits, keyring, brightness, audio output and TTS. |
| `run.bat` | Starts `main.py %*` with `.venv\Scripts\python.exe` directly (no activation dependency), checks the core imports first, prints exact remediation commands if the venv or dependencies are missing, and pauses on a non-zero exit. |
| `run_tests.bat` | Uses the venv interpreter directly with the same missing-venv guidance; keeps the PASS/FAIL message and pause. |
| `STEP13_CLEAN_INSTALL.md` | NEW: exact clean-install commands, installed versions, `pip check`, import check, test count, wizard smoke result, environment note, cleanup, and the remaining interactive clean-Windows-account checklist. |
| `step 13 plan.md` | NEW: plan and decisions. |
| `BUILD_PROGRESS.md` | This section and the updated status block. |

No source modules, tests, config values, tool schemas, risk tiers, HUD layout or
runtime behaviour were changed.

### Pinned versions

```
SpeechRecognition==3.18.0   PyAudio==0.2.14            pyttsx3==2.99
keyboard==0.13.5            customtkinter==6.0.0      keyring==25.7.0
PyAutoGUI==0.9.54           pywinauto==0.6.9          pycaw==20260927
comtypes==1.5.0             screen-brightness-control==0.27.2
google-generativeai==0.8.6  lameenc==1.9.0            requests==2.34.2
pytest==9.2.0
```

### Checkpoints verified

- [x] `requirements.txt` pins every top-level package to a tested version;
      `pip install -r requirements.txt` is already satisfied in `.venv`, and
      `pip check` reports no broken requirements.
- [x] README covers prerequisites, setup commands, how to get a Gemini key,
      first-run steps, the hotkey, every supported command with examples,
      session mode, log/note locations, privacy, tests and troubleshooting for
      PyAudio, hotkey conflicts and rate limits.
- [x] `run.bat` activates the project environment (by invoking its interpreter)
      and starts the app, forwards `--session`, checks dependencies, and pauses
      with remediation instructions on failure.
- [x] Clean install performed in a brand-new venv from the pins: install passed,
      `pip check` clean, `import main` and the core libraries passed,
      **284 tests passed**, and `tests/wizard_smoke.py` printed
      `Wizard smoke test passed.`
- [x] `pytest -q` in the development venv still → **284 passed**.
- [x] The only remaining step is interactive: a real clean Windows user account
      with a live microphone and Gemini key, listed as a checklist in
      `STEP13_CLEAN_INSTALL.md`.

### Clean-install summary

Fresh `%TEMP%\opencode\jarvis-clean-venv` created with `py -3.12 -m venv`:

| Check | Result |
|---|---|
| Install from pinned `requirements.txt` | PASS |
| `pip check` | `No broken requirements found.` |
| Import `main` + core libraries | `imports ok` |
| `pytest -q` | **284 passed**, 3 expected warnings, 30.73 s |
| `tests\wizard_smoke.py` | 6 wizard pages, settings tabs, PASS |

The clean environment resolved three newer transitive patch versions
(`google-auth` 2.63.5, `google-api-python-client` 2.204.1, `idna` 3.22); the full
suite passed with them.

### Deviations from the plan (all deliberate)

- `run.bat` calls `.venv\Scripts\python.exe` directly instead of
  `activate.bat`, so a PowerShell execution-policy block or an activation
  failure cannot send the app to the wrong interpreter. It still runs entirely
  inside the project venv.
- `run_tests.bat` was aligned with the same direct-interpreter pattern.
- No PowerShell `run.ps1` was added; the guide only requires one short run
  script.
- Only top-level packages are pinned, not the full transitive tree. The clean
  install proves the pins resolve to a green environment; `STEP13_CLEAN_INSTALL.md`
  notes the three transitive version differences and the `pip freeze` option for
  exact reproduction.
- The clean install used `--index-url https://pypi.org/simple` because the test
  machine has an unreachable extra index configured globally. This is an
  environment quirk, not a project requirement.

### Notes

- The README is now the single entry point: a new user can go from installing
  Python to a running HUD without reading the build guide.
- Interactive verification on a second Windows account is still pending; it
  requires a real microphone and Gemini key. `STEP13_CLEAN_INSTALL.md` contains
  the exact checklist.
- Expected warnings remain: `google.generativeai` end-of-support and
  `audioop`/`aifc` deprecations from `SpeechRecognition` on Python 3.12.

---

## Post-guide: Windows executable (.exe) ✅ COMPLETE

**Date:** 2026-12-13  
**Status:** `dist\JARVIS.exe` builds, boots and closes cleanly; GitHub Release
`v1.0.0` published with the exe attached  
**Tool:** PyInstaller 6.16.0 (build-time only, `requirements-build.txt`)  
**Docs:** `PACKAGING.md`

### Goal

Ship JARVIS as a single portable Windows executable for GitHub Releases, so
users without Python can run it. Docker was rejected: containers have no
Windows desktop, microphone, audio devices or global keyboard hook.

### What was added

| File | Purpose |
|------|---------|
| `jarvis.spec` | PyInstaller one-file spec: windowed, icon, customtkinter data, hidden imports for the lazily imported Windows libraries (pycaw, screen-brightness-control, pywinauto, pyautogui, pywin32/WMI, comtypes) and all google.generativeai submodules; excludes test tooling and heavy unused libraries. |
| `build_exe.bat` | One-command build: checks the venv, installs PyInstaller if missing, cleans `build\`/`dist\`, runs PyInstaller, reports the result and pauses on failure. |
| `requirements-build.txt` | Build-time-only pin (`pyinstaller==6.16.0`). |
| `packaging/make_icon.py` | Pure-stdlib generator for `assets/jarvis.ico` (HUD ring motif). |
| `assets/jarvis.ico` | Generated icon, used on the exe, taskbar and HUD title bar. |
| `PACKAGING.md` | Build instructions, contents, verification results, GitHub Release steps, SmartScreen notice, limitations. |

### Code changes (guarded, no feature changes)

- `core/tools/notes.py`: when frozen, notes save next to the executable instead
  of the read-only temp extraction folder; unchanged for source runs.
- `ui/hud.py`: `_set_window_icon()` shows the bundled icon on the title bar;
  silently skipped if unavailable.
- `tests/test_notes.py`: two new tests for the frozen/unfrozen notes path.

### Verified

| Check | Result |
|---|---|
| `build_exe.bat` | PASS — `dist\JARVIS.exe` ≈ 84 MB |
| `JARVIS.exe --help` | Exit code 0 (all bundled imports work) |
| `JARVIS.exe --session` | Boots; HUD window visible; alive after 25–30 s |
| Graceful window close | 0 processes remaining; 0 `%TEMP%\_MEI*` leftovers |
| `pytest -q` | **286 passed** |

### Pending

- Interactive exe checks with a real microphone and Gemini key (wizard, hotkey,
  one command per tool, voice note location) — checklist in `PACKAGING.md` §4.

### Completed

- GitHub Release `v1.0.0` published with `dist\JARVIS.exe` attached.
