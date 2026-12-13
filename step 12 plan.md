# Step 12 — Hardening and Error Handling Pass

**Status:** Planned, not started  
**Depends on:** Steps 1–11 complete  
**Source of truth:** `JARVIS Step-by-Step Build Guide.md`, Step 12 (lines 166–174)  
**Target date:** 2026-12-13  
**Branch:** `dev`  
**Baseline verified today:** `pytest -q` → **235 passed** in ~30.4 s (3 warnings from
`google.generativeai` / `audioop`). Last commit: `90bd2d6 Step 11: setup wizard,
settings, session mode and MP3 voice notes`.

---

## 1. Goal

Close every failure path in the existing system so that:

1. No microphone, a microphone unplugged mid-run, no internet, a bad or expired
   API key, rate limiting, a tool exception, a missing app, and a display without
   brightness support each produce a **clear spoken line and a clear HUD line**,
   and the app returns to a usable state. It must never crash or hang silently.
2. The global hotkey always stops everything the user expects it to stop:
   speech queued or in flight, a pending confirmation, and any plan that has not
   started executing yet.
3. Timers, notes and logs live in sensible folders, timers do not make Jarvis
   transcribe itself, and the app exits cleanly with no orphaned process.

The "Done when" condition from the guide: **each failure above has been forced at
least once and handled gracefully**.

Nothing in Step 12 adds a new user-facing feature. The only functional repairs are
for behaviour the earlier steps already promised but do not currently deliver
(broken HUD confirmation buttons, silent microphone failure, stale-plan execution,
and timer speech without a SPEAKING state). Those are hardening fixes, not new
features.

---

## 2. Decisions (proposed, to confirm during implementation)

| Decision | Choice | Why |
|---|---|---|
| Blocking microphone capture | Cannot be interrupted by the SpeechRecognition API. The hotkey sets SLEEPING immediately; the result is discarded after capture using the existing wake-id rule. | The existing architecture documents this limitation; replacing the capture API is a Step 13+ change. |
| Blocking Gemini request | Same rule: the request may finish, but the state check before authorization/execution prevents any tool from running or being spoken after the hotkey stops Jarvis. | Avoids a large async rewrite while meeting the stop guarantee for actions. |
| HUD Yes/No buttons | Reconnect them by consuming `hud.answer_queue` inside the confirmation loop, in addition to voice. | They are currently dead code in production: `answer_queue` is written but never read. |
| Confirmation timeout | Hide the panel, do **not** execute, and speak a clear timeout line. | The guide says silence counts as no and must be said aloud. |
| Microphone unavailable at startup | Start in a degraded-but-usable mode with an `UnavailableMicrophoneSource`; every capture returns `MIC_ERROR`. | "No mic" must not prevent the HUD from starting. |
| TTS unavailable | Use a `NullFeedback` fallback; the HUD still reports everything. | The listening loop must never enter SPEAKING with no worker that can finish it. |
| Hotkey registration failure | Try `HOTKEY_ALTERNATIVES` automatically, persist the first working key, and tell the user. | "Make sure the hotkey always works" otherwise depends on the user finding the gear. |
| Unexpected exceptions | Guard the listening loop per iteration, guard startup stages, install process/thread/Tk hooks, publish a HUD error, and speak a throttled line. | "Never crash or hang silently." |
| Tool exception text | Speak a generic failure line; log the raw exception detail. | Avoids speaking stack/internal text while keeping diagnostics. |
| Timer speech | Transition LISTENING → SPEAKING before speaking when possible. | Otherwise Jarvis can transcribe its own timer announcement. |
| Notes folder | Keep the project `voice notes/` folder (Step 10/11 decision). | Already agreed and gitignored. |
| Log/calibration/settings folder | Keep `%APPDATA%\Jarvis\`; create it if missing. | Already agreed. |
| NIM, packaging, pinned requirements | Out of scope. | Step 13. |

---

## 3. What already works

- The voice pipeline (wake, capture, recognizer, LLM, executor, speech) runs.
- Typed recognition outcomes already exist: `SPEECH`, `SILENCE`,
  `UNINTELLIGIBLE`, `SERVICE_FAILURE`, `MIC_ERROR`.
- LLM failures already map to distinct messages (missing/bad key, rate limit,
  timeout, network, model error, invalid response).
- All tool handlers return strings and usually catch their own exceptions.
- The state machine supports wake-id race protection, async confirmation,
  hotkey re-registration with rollback, and on-sleep/on-wake/on-error callbacks.
- The loop already avoids capturing while SPEAKING and discards stale results.
- Session mode reports key/mic/hotkey checks.

Step 12 builds on this rather than replacing it.

---

## 4. Verified gaps and P0 correctness bugs

These were found by reading the current code, not by guessing. The P0 items can
cause unintended actions or a permanently stuck assistant.

### 4.1 P0 — stale plan can execute after a failed LLM call

`LLMProcessor.process()` sets `self.last_plan` only on success and never clears it.
`main._LlmWithExecutor.process()` then reads `last_plan` even when
`LLMProcessor.process()` returned an error line.

Failure sequence today:

1. "open chrome" succeeds → `last_plan = open chrome`.
2. Next command hits a rate limit / bad key / invalid response.
3. Jarvis speaks the error line, then `_LlmWithExecutor` authorizes and re-executes
   the **previous** plan (`open chrome`) because `last_plan` is stale.

**Fix:** clear `last_plan` at the start of every `LLMProcessor.process()` call and
only set it after validation succeeds.

### 4.2 P0 — a valid plan with empty `speech` is never executed

`LLMProcessor.process()` returns `plan.speech or None`.
`_LlmWithExecutor.process()` returns early when the line is `None`, so a valid plan
with actions but an empty speech string never reaches the executor.

**Fix:** do not use the spoken line as a proxy for "there is a plan". Read
`last_plan` independently and execute when it exists.

### 4.3 P0 — an empty tool result can leave Jarvis stuck in SPEAKING

If a handler returns `""`, `_LlmWithExecutor` can return `""`. The loop checks
`line is not None`, transitions PROCESSING → SPEAKING, calls `feedback.speak("")`
(which returns immediately), and no `on_speech_finished` fires. Jarvis then stays
in SPEAKING forever.

**Fix:** normalize empty/whitespace lines to `None`; only enter SPEAKING when a
non-empty line exists **and** feedback is available.

### 4.4 P0 — HUD Yes/No buttons do nothing in production

`HUD._on_confirm_yes/no` put `"yes"`/`"no"` on `hud.answer_queue`, and
`Executor` receives that queue, but after the Step 9 rewrite to asynchronous
confirmation nothing reads it. `ConfirmationWait` is only used by tests.

**Fix:** poll and drain `answer_queue` inside `ListeningLoop._handle_confirmation_capture()`
(before and after each capture), and drain stale answers whenever a new
confirmation starts.

### 4.5 Confirmation timeout is silent

The state-machine timer resolves the confirmation as `"no"`; the listening loop
then calls `continue_after_confirmation("no")`, but `resolve_and_proceed()` sees
that the confirmation is already gone and returns `None`. Nothing is spoken.

**Fix:** detect "resolved with no voice/button answer" as a timeout, clear the
pending plan, publish `ConfirmClearedEvent`, and speak a timeout line.

### 4.6 Microphone failure is silent

`ListeningLoop._handle_result()` returns `None` immediately for `MIC_ERROR` after
publishing one `RecognitionEvent`. It never calls `ResultHandler`, so the spoken
`config.MSG_MIC_ERROR` line is never used.

**Fix:** on the first `MIC_ERROR`, go through `ResultHandler` and speak the line
(subject to cooldown), then keep the existing 2 s backoff and publish-on-change
behaviour.

### 4.7 Hotkey does not stop a plan whose LLM call is already in flight

The loop checks the wake id after `get_command()`, but `_handle_result()` performs
the LLM call **and** authorization/execution inside the same call. If the user
presses the hotkey while the LLM is thinking, the plan can still execute before the
CAS check.

**Fix:** give `_LlmWithExecutor` a reference to the state machine and check
`get_state() == PROCESSING` immediately before `authorize()` and again before
`execute_steps()`. Any non-PROCESSING state means "discard, do not execute".

### 4.8 Pending plan not cleared on sleep or timeout

`_LlmWithExecutor._pending_plan` survives a hotkey sleep and a confirmation
timeout. It is benign today only because the next confirmation overwrites it, but
it is stale state.

**Fix:** add `cancel_pending()` and `Executor.cancel_confirmation()`, wired to
on-sleep and every confirmation-abort path.

### 4.9 Timer speech can be transcribed

`TimerManager._fire()` calls `feedback.speak()` directly while the loop may be in
LISTENING, without transitioning to SPEAKING. Jarvis can capture its own alert.

**Fix:** inject the state machine into the timer manager; if LISTENING, CAS to
SPEAKING before speaking. If SLEEPING, speak without changing state (mic closed).
If PROCESSING/SPEAKING, just queue the alert.

### 4.10 Google recognition can hang with no network

`GoogleRecognizer` never sets `Recognizer.operation_timeout`; SpeechRecognition
passes `None` to `urlopen`, so a black-holed connection can hang far longer than
the UI is willing to wait.

**Fix:** set `operation_timeout = config.RECOGNITION_TIMEOUT` (10 s).

### 4.11 The `answer` tool leaks raw exceptions and misses LLM failure classes

`core/tools/answer.py` catches every exception and returns
`"Error: I couldn't answer that (<raw exception>)."`, so a bad key, rate limit, or
network failure does not get the distinct messages used by the LLM layer.

**Fix:** reuse the Gemini error classifier; return its spoken message.

### 4.12 `open_app` still uses the case-sensitive focus path

`apps.open_app()` uses `title_re=f".*{name}.*"`, which is case-sensitive in
pywinauto and was the root cause of the Step 10 Notepad bugs. `connect_window()`
already fixes this for `close_app`, `is_app_running`, and `type_text`.

**Fix:** use `connect_window()` in `open_app()` too; never launch a duplicate when
a window exists but focus fails.

### 4.13 Brightness/volume failures leak raw details

`brightness.set_brightness()` returns the raw exception. On a display without DDC
support this can be a long technical string. `volume` has the same issue when no
audio endpoint exists.

**Fix:** return short user-facing messages; log the detail.

### 4.14 Log directory is not guaranteed

`Logger.log()` opens the file and silently swallows failure. If `%APPDATA%\Jarvis`
does not exist yet, every command log is lost without notice.

**Fix:** create the parent directory in `Logger.__init__` (and before each write,
best effort).

### 4.15 Voice notes cannot tell "mic dead" from "silence"

`MicrophoneSource.capture_audio()` returns `None` for both `WaitTimeoutError` and
a microphone error, so `voice_note` always says "I didn't hear anything."

**Fix:** record `last_capture_error` on the source and return the microphone
message when the capture failed.

### 4.16 No process/thread/Tk crash hooks and no guarded startup

- `ListeningLoop._run()` has no top-level try/except; one unexpected exception
  kills the only capture thread while the HUD stays alive (silent deafness).
- `main._startup()` and service construction can raise before the loop starts; Tk
  prints a traceback and the app appears hung.
- Unhandled exceptions in background threads or Tk callbacks are only printed to
  the console (and Step 13 may remove the console).

**Fix:** per-iteration loop guard + startup guards + `core/crash.py` hooks that log,
publish a HUD error, flash ERROR, and speak a throttled line.

### 4.17 Tool results are not mirrored on the HUD

The final line (tool result, LLM answer, confirmation result) is spoken but never
published as a `MessageEvent`; line 2 can keep showing an old status. Also
`HUD._handle_message()` ignores `slot="heard"` and writes everything to the status
line.

**Fix:** publish the final line on the status line; honour the `heard` slot; colour
error statuses distinctly.

### 4.18 Shutdown is not fully guarded

`on_close()` runs the shutdown steps in a straight line; one failure skips the
rest. `Feedback.stop()` does not cancel an in-flight utterance first. Timers are
not cancelled. Voice-note capture or an LLM call can outlive the window.

**Fix:** idempotent, per-step-guarded shutdown; cancel feedback and timers; clear
confirmation; bounded joins; daemon threads for anything that cannot be joined.

---

## 5. Architecture changes

### 5.1 Layered resilience

```
Startup layer      guarded construction + degraded fallbacks + hotkey fallback
Listening layer    per-iteration guard + state recovery + final HUD status
Execution layer    state guard before authorize/execute + stale-plan clearing
Confirmation layer answer queue + timeout + abort + sleep cancellation
Feedback layer     availability flag + cancel-before-stop + NullFeedback
HUD layer          slot-aware messages + error colour + crash status
Shutdown layer     idempotent guarded order + timer/confirmation cleanup
```

### 5.2 Target startup sequence

```
settings load
HUD create (main thread)
logger / recognizer / mic (fallback if unavailable) / feedback (fallback if unavailable)
registry, provider, processor, executor, wrapper
crash reporter installed (sys, threading, Tk)
listening loop created (with hud.answer_queue)
timer manager configured (feedback, publisher, state machine)
wizard built; gear wired; close handler wired
hud.show(); root.after(50, _startup); mainloop
    _startup:
        if session mode:
            register hotkey with fallback
            self-check key/mic/hotkey
            show results
        else:
            first-run wizard (guarded, skippable)
            register hotkey with fallback
            warn if none worked
        update footer, start loop (guarded)
```

### 5.3 Target shutdown sequence

```
on_close (idempotent)
  1. wizard.close()
  2. state_machine.clear_confirmation()
  3. timer_manager.shutdown()
  4. state_machine.unregister_hotkey()
  5. listening_loop.stop(timeout=5)   (only if started)
  6. feedback.stop()                  (cancel first, then join up to 5 s)
  7. HUD destroy
```

Every step is individually guarded and logged. The process exits even if a
blocking capture or TTS utterance cannot be interrupted, because those threads are
daemons and the joins are bounded.

### 5.4 Stop semantics

| Stop trigger | Immediate effect | Deferred effect |
|---|---|---|
| Hotkey while SPEAKING | state SLEEPING; `feedback.cancel()` clears queue; `started-word` callback stops the engine | in-flight word boundary only |
| Hotkey while confirmation pending | state SLEEPING; state machine clears confirmation; HUD hides panel; pending plan cleared | blocking confirmation capture ends (≤ 4 s) and the result is ignored |
| Hotkey while PROCESSING | state SLEEPING; wake id unchanged until next wake | LLM call finishes, then wrapper sees non-PROCESSING and returns without authorizing/executing |
| Hotkey while LISTENING capture | state SLEEPING; mic releases after capture ends | capture result discarded by wake-id/state check; ≤ phrase limit |
| HUD No / voice "no" | confirmation resolves no; panel hides; refusal spoken | none |
| Confirmation timeout | confirmation resolves no; panel hides; timeout line spoken | pending plan cleared |

### 5.5 Threading rules (unchanged)

- Tk/customtkinter only on the main thread.
- Listening loop, feedback worker, timers, hotkey callback are background threads.
- Background threads communicate only through `event_queue.put` / `answer_queue`.
- All new blocking work (none is added to the main thread) stays on workers.

---

## 6. File-by-file plan

| File | Type | Work |
|---|---|---|
| `config.py` | edit | Add recognition timeout, loop/mic backoff constants, and the new spoken messages (confirmation timeout, internal error, audio unavailable, brightness unsupported, tool failed, hotkey fallback, TTS unavailable). |
| `core/crash.py` | **new** | `CrashReporter`: log + HUD `MessageEvent` + ERROR flash + throttled spoken line; install `sys.excepthook`, `threading.excepthook`, Tk `report_callback_exception`; never raises. |
| `core/logger.py` | edit | Create the log parent directory on init and before writes; keep never-raise behaviour. |
| `core/recognizer.py` | edit | Set `operation_timeout = config.RECOGNITION_TIMEOUT`. |
| `core/listener.py` | edit | `UnavailableMicrophoneSource`; `last_capture_error`; `ListeningLoop` answer queue; guarded iteration; MIC_ERROR speech; final status publish; confirmation timeout/button/abort/sleep handling; feedback availability; stop checks. |
| `core/state_machine.py` | edit | Invoke transition callbacks through a guarded helper so a bad callback cannot break the hotkey or state machine. |
| `core/feedback.py` | edit | `available` flag; cancel-before-stop; `NullFeedback` fallback with `available = False`. |
| `core/llm/processor.py` | edit | Clear `last_plan` at the start of every call; catch unexpected provider/validation exceptions and convert them to a spoken line. |
| `core/llm/gemini.py` | edit | Add public `classify_error(exc)` wrapper around `_classify_error` for reuse by `answer.py`. |
| `core/tools/executor.py` | edit | `cancel_confirmation()`; drain stale button answers before asking; sanitize tool-exception text; guard confirmation publication. |
| `core/tools/answer.py` | edit | Classify failures with the Gemini classifier and return distinct spoken messages. |
| `core/tools/apps.py` | edit | `open_app()` uses `connect_window()`; focus failure does not launch a duplicate. |
| `core/tools/brightness.py` | edit | Return `config.MSG_BRIGHTNESS_UNSUPPORTED`; log detail. |
| `core/tools/volume.py` | edit | Return `config.MSG_AUDIO_UNAVAILABLE` on endpoint failure; log detail. |
| `core/tools/notes.py` | edit | Report microphone failure distinctly; optionally discard a note if Jarvis was slept/woken during recording. |
| `core/tools/timers.py` | edit | Optional state-machine injection; LISTENING → SPEAKING before firing; `shutdown()`; daemon-thread cleanup. |
| `ui/hud.py` | edit | Honour `MessageEvent.slot`; colour error statuses; keep final-line updates; no layout redesign. |
| `ui/setup_wizard.py` | edit | Small `show_startup_error(message)` helper (reuses `messagebox.showerror` with the HUD as parent); no wizard redesign. |
| `main.py` | edit | Crash hooks; guarded construction/fallbacks; hotkey fallback helper; wrapper state guard/cancel/empty-line fixes; pass `answer_queue` to the loop; timer state machine; guarded `_startup`; idempotent guarded `on_close`. |
| `tests/test_listener.py` | edit | Loop guard, MIC_ERROR speech, confirmation buttons/timeout/abort/sleep, capture error, fallback source. |
| `tests/test_executor.py` | edit | Cancel confirmation, stale-answer drain, sanitized tool errors. |
| `tests/test_llm_processor.py` | edit | Stale-plan clearing, empty-speech plan execution, wrapper cancellation/empty results. |
| `tests/test_state_machine.py` | edit | Callback exception cannot break transitions/toggle. |
| `tests/test_timers.py` | edit | SPEAKING transition, sleeping behaviour, shutdown. |
| `tests/test_answer.py` | edit | Bad key, rate limit, network, generic failure messages. |
| `tests/test_apps.py` | edit | Case-insensitive existing-window focus; no duplicate launch on focus failure. |
| `tests/test_brightness.py` | edit | Unsupported-display message. |
| `tests/test_volume.py` | edit | Missing-audio-endpoint message. |
| `tests/test_notes.py` | edit | Mic-error vs silence; optional sleep cancellation. |
| `tests/test_logger.py` | edit | Missing parent directory is created. |
| `tests/test_recognizer.py` | edit | Operation timeout is configured. |
| `tests/test_crash.py` | **new** | Reporter never raises, publishes one error event, survives a failing publisher/feedback. |
| `tests/test_main.py` | **new** | `_register_hotkey_with_fallback` success/fallback/total-failure. |
| `STEP12_MANUAL_TESTING.md` | **new** | Every forced failure, stop scenario, folder check and clean-exit check. |
| `BUILD_PROGRESS.md` | edit | Step 12 section, test count, deviations, manual results. |
| `README.md` | edit | Exact log/notes folders, error/stop behaviour, troubleshooting rows. |
| `step 12 plan.md` | this file | Plan. |

No changes to `run.bat`, `requirements.txt`, the risk table, tool schemas, the LLM
prompt, or the HUD layout.

---

## 7. Detailed implementation stages

Run the full suite after each stage. Keep the old tests green without weakening
their assertions.

### Stage 1 — Safety net, messages, folders

**`config.py` additions**

```python
# Recognition request timeout (prevents a network hang)
RECOGNITION_TIMEOUT = 10.0

# Recovery backoffs
MIC_ERROR_BACKOFF = 2.0
LOOP_ERROR_BACKOFF = 1.0

# Crash/error reporting
CRASH_SPEAK_COOLDOWN = 30.0

# New spoken messages
MSG_CONFIRM_TIMEOUT = "No answer, so I cancelled it."
MSG_INTERNAL_ERROR = "Something went wrong, but I'm still running."
MSG_AUDIO_UNAVAILABLE = "I can't find an audio output device."
MSG_BRIGHTNESS_UNSUPPORTED = "I can't control the brightness on this display."
MSG_TOOL_FAILED = "Something went wrong while doing that."
MSG_TTS_UNAVAILABLE = "Voice output is unavailable."
MSG_HOTKEY_FALLBACK = "That hotkey is taken. I'm using {hotkey} instead."
```

**`core/logger.py`**

- In `__init__`, best-effort `self.log_path.parent.mkdir(parents=True, exist_ok=True)`.
- In `log()`, repeat the mkdir inside the existing try before opening the file.
- Keep the final `except Exception: pass` so logging never crashes a command.

**`core/crash.py`**

```python
class CrashReporter:
    def __init__(self, publish=None, feedback=None, state_machine=None,
                 log=None, speak_cooldown=config.CRASH_SPEAK_COOLDOWN) -> None: ...

    def report(self, exc: BaseException, where: str = "background") -> None:
        """Log, publish a HUD error, flash ERROR, and speak (throttled).
        Never raises and never re-enters itself."""

    def install(self, root=None) -> None:
        """Install sys.excepthook, threading.excepthook and (if given)
        root.report_callback_exception."""
```

Rules:

- `report()` uses a re-entrancy flag so a failure inside reporting cannot loop.
- Publish `MessageEvent(config.MSG_INTERNAL_ERROR, slot="status", kind="error")`
  when a publisher exists.
- Call `state_machine.error_flash("Internal error")` when available and catch.
- Speak `config.MSG_INTERNAL_ERROR` at most once per cooldown when feedback is
  available; catch.
- Log with the real traceback (`exc_info=(type(exc), exc, exc.__traceback__)`).
- `install(root)` wraps the hooks so the default handlers are not double-called;
  no-op safely when hooks are unavailable.

**Tests**

- `tests/test_logger.py::test_logger_creates_missing_parent_directory`.
- `tests/test_crash.py::test_report_publishes_and_never_raises`.
- `tests/test_crash.py::test_report_survives_failing_publisher_and_feedback`.
- `tests/test_crash.py::test_report_is_throttled_for_speech` (two reports → one
  spoken line, two HUD events is acceptable).

**Checkpoint:** full suite green with 4 new tests.

---

### Stage 2 — LLM correctness and execution guards

**`core/llm/processor.py`**

At the very start of `process(text)`:

```python
self.last_plan = None
```

Then:

- Set `last_plan` only after `validate_plan()` succeeds.
- Wrap the provider call:
  - `except LLMError` → existing distinct message.
  - `except Exception` → log, log a command cycle with outcome `llm_error`,
    publish `config.MSG_LLM_INVALID_RESPONSE`, return it.
- Wrap `validate_plan()` in try/except; an exception counts as an invalid plan.

This fixes P0 §4.1 and prevents a provider bug from killing the listening thread.

**`main._LlmWithExecutor`**

New constructor argument:

```python
def __init__(self, processor, executor, state_machine=None) -> None: ...
```

New helpers:

```python
def _cancelled(self) -> bool:
    """True when a state machine exists and we are no longer PROCESSING."""

def cancel_pending(self) -> None:
    """Drop a plan awaiting confirmation without executing it."""
```

`process()` algorithm:

1. `line = self._processor.process(text)`.
2. `plan = self._processor.last_plan`.
3. If `plan is None`: return `line` (error/greeting).
4. If `self._cancelled()`: `self.cancel_pending()`; return `None`.
5. `decision = executor.authorize(plan.steps)` (guarded by try/except →
   `config.MSG_TOOL_FAILED`).
6. If `decision == "proceed"`:
   - Re-check `_cancelled()`; if cancelled, return `None`.
   - `results = executor.execute_steps(...)` (guarded).
   - Filter empty results; join non-empty with `"; "`.
   - If the joined text is non-empty, return it.
   - Otherwise return `line` **if it is a non-empty string**, else `None`.
7. If `decision == AWAITING`:
   - Re-check `_cancelled()`; if cancelled, call `executor.cancel_confirmation()`,
     `cancel_pending()`, and return `None`.
   - Store `_pending_plan`, return `None`.
8. Otherwise return the refusal message (if empty, return
   `config.MSG_TOOL_FAILED`).

`continue_after_confirmation(answer)`:

- Pop the pending plan.
- If `self._cancelled_after_confirmation()` (state is not LISTENING), clear the
  confirmation and return `None`.
- Delegate to `executor.resolve_and_proceed`.
- Normalize an empty return to `None`.

**`core/tools/executor.py`**

- `cancel_confirmation()`:

```python
def cancel_confirmation(self) -> None:
    """Clear a pending confirmation and hide the HUD panel. Never raises."""
```

- `_ask_confirmation()` calls `_drain_answers()` first so a stale button click
  from a previous confirmation can never answer the new one.
- `_execute_step()` exception text becomes
  `f"Error: {tool_name.replace('_', ' ')} failed. Check the log for details."`
  while `log.exception` keeps the detail.
- `resolve_and_proceed()` returns `None` when the result/speech line is empty.

**Tests**

- `test_llm_processor.py::test_process_failure_clears_last_plan`.
- `test_llm_processor.py::test_wrapper_executes_plan_with_empty_speech`.
- `test_llm_processor.py::test_wrapper_does_not_execute_after_sleep`.
- `test_llm_processor.py::test_wrapper_normalizes_empty_results`.
- `test_llm_processor.py::test_wrapper_cancel_pending_clears_plan`.
- `test_executor.py::test_cancel_confirmation_hides_panel`.
- `test_executor.py::test_ask_confirmation_drains_stale_answers`.
- `test_executor.py::test_execute_step_sanitizes_exception`.

**Checkpoint:** a failed LLM call can never re-run the previous plan; a valid plan
with empty speech still executes; a sleep during the LLM call prevents execution.

---

### Stage 3 — Recognition and listening-loop resilience

**`core/recognizer.py`**

```python
self._recognizer.operation_timeout = config.RECOGNITION_TIMEOUT
```

This converts a black-holed network into `RequestError`/socket timeout →
`SERVICE_FAILURE` instead of an indefinite hang.

**`core/listener.py` — microphone types**

```python
class UnavailableMicrophoneSource(Listener):
    """Mic-less fallback used when PyAudio or the device cannot be opened."""

    def __init__(self, reason: str = "Microphone unavailable.") -> None: ...
    def get_command(...) -> CommandResult:   # MIC_ERROR
    def capture_audio(...) -> None:          # sets last_capture_error
    def capture_confirmation(...) -> CommandResult:  # MIC_ERROR
    def calibrate_noise(...) -> float:       # raises RuntimeError(reason)
```

`MicrophoneSource` gains `self.last_capture_error = ""`:

- Clear it at the start of `capture_audio()`.
- Set it on every non-timeout exception.
- `WaitTimeoutError` leaves it empty (true silence).

**`core/listener.py` — loop structure**

Refactor the current `_run()` body into `_run_once()` and wrap it:

```python
def _run(self) -> None:
    while not self._stop.is_set():
        try:
            self._run_once()
        except Exception:
            self._handle_loop_error()
```

`_handle_loop_error()`:

1. `log.exception`.
2. If the state is PROCESSING or SPEAKING, CAS back to LISTENING (never wake
   from SLEEPING).
3. Publish `MessageEvent(config.MSG_INTERNAL_ERROR, "status", "error")`.
4. Speak the same line at most once per `CRASH_SPEAK_COOLDOWN`.
5. Sleep `config.LOOP_ERROR_BACKOFF`.

This keeps the only capture thread alive and visible in the HUD.

**`_handle_result()` — MIC_ERROR**

```python
if result.kind == ResultKind.MIC_ERROR:
    first = not self._mic_error_reported
    self._mic_error_reported = True
    if first:
        self._publish_result(result)
        if self._handler is not None:
            return self._handler.handle(result)   # spoken MSG_MIC_ERROR
    return None
```

Keep the 2 s backoff in `_run_once()` and clear the flag on recovery. The existing
publish-on-change tests must still pass.

**`_run_once()` — final line handling**

- Use `if line is not None and str(line).strip():` instead of `line is not None`.
- Only CAS PROCESSING → SPEAKING when feedback is available
  (`getattr(self._feedback, "available", True)` and not `None`).
- Publish the final line as a HUD status event before speaking; classify obvious
  error prefixes (`Error`, `Refused`, `Cancelled`, `I can't`, `I couldn't`) as
  `kind="error"`.
- If there is no line, no feedback, or an empty line, CAS PROCESSING → LISTENING.
- Guard `self._handler.commit(...)` and `self._feedback.speak(...)` with
  `is not None`.

**`core/state_machine.py` — callback safety**

Add:

```python
def _invoke(self, callback, label: str) -> None:
    """Run a transition callback; log and swallow its exception."""
```

Use it in `transition()`, `transition_if()`, `toggle_wake()`, and
`error_flash()` instead of calling callbacks directly. This guarantees a broken
cue/cancel callback cannot break the hotkey or leave the state half-updated.

**Tests**

- `test_recognizer.py::test_operation_timeout_is_configured`.
- `test_listener.py::test_unavailable_microphone_returns_mic_error`.
- `test_listener.py::test_capture_audio_records_last_error`.
- `test_listener.py::test_mic_error_is_spoken_once`.
- `test_listener.py::test_safe_iteration_survives_handler_exception_and_recovers_state`.
- `test_listener.py::test_loop_does_not_enter_speaking_without_feedback`.
- `test_state_machine.py::test_sleep_callback_exception_does_not_break_transition`.
- `test_state_machine.py::test_toggle_survives_callback_exception`.

**Checkpoint:** killing the handler, removing feedback, or unplugging the mic
cannot kill or freeze the loop; microphone failure is spoken once.

---

### Stage 4 — Confirmation hardening and stop guarantees

**`core/listener.py` — constructor**

```python
ListeningLoop(..., answer_queue: queue.Queue | None = None)
```

Store `self._answer_queue`.

**`_handle_confirmation_capture()` rewrite**

Algorithm:

1. Read the confirmation; return if none.
2. Drain any stale button answers (discard).
3. Publish "Listening for yes or no..." and play the wake cue; wait 1 s.
4. Loop while no answer and `resolve_event` is not set:
   - If `_stop` is set → return (shutdown).
   - If state is SLEEPING → clear confirmation, publish `ConfirmClearedEvent`,
     cancel the pending plan, return.
   - Check the answer queue non-blocking:
     - `"yes"` → answer yes.
     - `"no"` / `"cancelled"` → answer no.
   - Capture with `capture_confirmation(listen_timeout=4.0, phrase_time_limit=6.0)`.
   - `SPEECH` → `match_answer`; yes/no resolves, unclear keeps listening.
   - `MIC_ERROR` → clear confirmation, hide panel, cancel pending plan, speak
     `MSG_MIC_ERROR` (if available), return.
   - `SERVICE_FAILURE` → count consecutive failures; after two, clear, hide, cancel
     pending, speak `MSG_SERVICE_FAILURE`, return.
5. If no answer:
   - If the resolve event fired (timeout) → `timed_out = True`, answer `"no"`.
   - Otherwise (only possible on a race) treat as no.
6. If timed out:
   - `llm_processor.cancel_pending()`.
   - Line = `config.MSG_CONFIRM_TIMEOUT`.
7. Else: `line = llm_processor.continue_after_confirmation(answer)`.
8. Publish `ConfirmClearedEvent`.
9. If the line is non-empty and feedback is available, CAS LISTENING → SPEAKING
   and speak; also publish the line as HUD status.
10. Wrap every processor/feedback/queue call; this method must never raise.

Button latency is bounded by one blocking confirmation capture (≤ 4 s). Document
that in the manual test guide. The timeout line is spoken exactly once.

**`main._LlmWithExecutor`**

- Use the Stage 2 state guards.
- `cancel_pending()` clears `_pending_plan`.
- On sleep, main calls both `cancel_pending()` and `executor.cancel_confirmation()`.

**`main._on_sleep`**

Replace the current lambda with a named function:

```python
def _on_sleep() -> None:
    feedback.play_sleep_cue()
    feedback.cancel()
    llm_with_executor.cancel_pending()
    executor.cancel_confirmation()
```

`Executor.cancel_confirmation()` publishes `ConfirmClearedEvent`, so the panel
disappears even when the sleep was triggered by something other than the HUD state
event.

**`core/tools/notes.py` — optional stop check**

Add a module-level `configure(state_machine=None)` (matching the timer manager
pattern). In `voice_note()`:

- Record `wake_id` and state before capture.
- After capture, if the wake id changed or the state is no longer PROCESSING,
  return `"Cancelled."` and do not save.
- This cannot stop the blocking capture, but it prevents saving a note after the
  user stopped Jarvis. Wire `notes.configure(state_machine=sm)` from main.

**Tests**

- `test_listener.py::test_confirmation_button_yes_resolves_and_speaks`.
- `test_listener.py::test_confirmation_button_cancelled_is_no`.
- `test_listener.py::test_confirmation_timeout_speaks_and_does_not_execute`.
- `test_listener.py::test_confirmation_mic_error_aborts`.
- `test_listener.py::test_confirmation_sleep_clears_without_executing`.
- `test_listener.py::test_confirmation_stale_answer_is_ignored`.
- `test_executor.py::test_cancel_confirmation_hides_panel` (if not already in
  Stage 2).
- `test_notes.py::test_voice_note_cancelled_after_sleep_is_not_saved`.

Use fake feedback/LLM/state machine and monkeypatch `time.sleep` where the test
does not need real timing. For the timeout test, use a short real timeout
(0.05–0.1 s) so the state-machine timer actually fires.

**Checkpoint:** voice and button answers both work; timeout, mic failure, service
failure, and sleep all hide the panel, do not execute, and leave Jarvis usable.

---

### Stage 5 — Startup, fallbacks and clean shutdown

**`core/feedback.py`**

- Add `available = True` to `Feedback`.
- `stop()` calls `cancel()` first, then puts the sentinel, then joins only if the
  thread is alive (timeout 5 s).
- Add `NullFeedback`:

```python
class NullFeedback:
    available = False
    def __init__(self): self.idle = threading.Event(); self.idle.set()
    on_speech_finished = None
    def speak(self, text): pass
    def cancel(self): pass
    def stop(self): pass
    def play_wake_cue(self): pass
    def play_sleep_cue(self): pass
    def play_error_cue(self): pass
    def cue_duration(self): return 0.0
```

**`core/tools/timers.py`**

- `configure(feedback=None, publish=None, state_machine=None)`.
- In `_fire()`:
  - Publish the HUD alert as today.
  - If feedback is available and the state is LISTENING, CAS to SPEAKING first.
  - If SLEEPING, speak without changing state (mic closed).
  - If PROCESSING/SPEAKING, queue the alert without changing state.
  - Never let a state/feedback exception prevent the HUD alert.
- Add `shutdown()` that marks and clears all timers; used by `on_close`.
- Keep the module-level singleton API unchanged.

**`main.py` — construction fallbacks**

- Create `logger` before `feedback`.
- Wrap `MicrophoneSource(recognizer)`:
  - On exception: `UnavailableMicrophoneSource(str(exc))`; publish
    `MSG_MIC_ERROR` as an error status; log.
- Wrap `Feedback(logger=logger)`:
  - On exception: `NullFeedback()`; publish `MSG_TTS_UNAVAILABLE`; log.
- Wrap the provider build: on exception, log and publish
  `MSG_INTERNAL_ERROR`, but keep the existing provider if possible. (Provider
  constructors are currently trivial; this is a safety net.)
- Publish startup path information at INFO: log file, notes folder, settings file.

**`main.py` — hotkey fallback**

```python
def _register_hotkey_with_fallback(state_machine, settings_store, preferred):
    """Try preferred, then config.HOTKEY_ALTERNATIVES. Persist the winner.
    Returns the registered hotkey or None."""
```

Rules:

- Skip duplicates and the preferred key.
- On success:
  - If it differs from `preferred`, load current settings, save the new hotkey,
    and log if the save fails.
  - Return the chosen key.
- On total failure: log the last `RuntimeError` and return `None`.

In `_startup`:

- Session mode: register with fallback; pass `hotkey_registered=chosen is not None`
  to `session_self_check`.
- Normal mode: wizard first (guarded), reload settings, then register with
  fallback.
- If a fallback was used, publish `MSG_HOTKEY_FALLBACK.format(hotkey=chosen)` and
  update the footer.
- If none worked, set the footer to `"Hotkey: unavailable — open settings"`, show
  the existing hotkey warning dialog, and still start the loop. The gear can
  re-register a key live.
- Never let a toast/dialog/state-machine exception prevent `loop.start()`.

**`main.py` — guarded `_startup`**

- `if loop_started or _closing: return`.
- Wrap session check, first-run detection, wizard, hotkey registration, and loop
  start in separate `try/except` blocks.
- On any unexpected startup error: log, publish `MSG_INTERNAL_ERROR`, attempt
  `state_machine.error_flash`, and continue to start the loop when possible.

**`main.py` — crash reporter**

```python
crash = CrashReporter(publish=publish, feedback=feedback,
                      state_machine=sm, log=log)
crash.install(hud.root)
```

Install after the HUD/feedback exist and before `_startup` is scheduled.

**`main.py` — idempotent guarded close**

```python
_closed = False

def on_close() -> None:
    nonlocal _closed
    if _closed:
        return
    _closed = True
    steps = [
        ("wizard", wizard.close),
        ("confirmation", sm.clear_confirmation),
        ("timers", timer_manager.shutdown),
        ("hotkey", sm.unregister_hotkey),
        ("loop", lambda: loop.stop(timeout=5.0) if loop_started else None),
        ("feedback", feedback.stop),
    ]
    for label, step in steps:
        try:
            step()
        except Exception:
            log.exception("Shutdown step %r failed", label)
```

- `Loop.stop` already tolerates `_thread is None`.
- `Feedback.stop` cancels before joining.
- The process exits even if a blocking capture/TTS call cannot be interrupted;
  those threads are daemons and the joins are bounded.

**`ui/setup_wizard.py`**

Add:

```python
def show_startup_error(self, message: str) -> None:
    """Show a non-fatal startup warning with the HUD as parent. Never raises."""
```

Use `messagebox.showwarning("JARVIS startup", message, parent=self.hud.root)` and
catch.

**Tests**

- `tests/test_main.py::test_hotkey_preferred_succeeds` (no save).
- `tests/test_main.py::test_hotkey_falls_back_and_persists`.
- `tests/test_main.py::test_hotkey_all_fail_returns_none`.
- `tests/test_timers.py::test_fire_transitions_listening_to_speaking`.
- `tests/test_timers.py::test_fire_speaks_while_sleeping_without_state_change`.
- `tests/test_timers.py::test_shutdown_clears_timers`.
- `tests/test_feedback.py::test_stop_cancels_in_flight_first`.
- `tests/test_feedback.py::test_null_feedback_is_safe` (no exception on every
  public method).

**Checkpoint:** no-mic and no-TTS start in degraded mode; a taken hotkey falls
back automatically; closing the window always cancels timers/hotkey/loop/feedback
even if one step fails.

---

### Stage 6 — Tool failure messages and timer/note behaviour

**`core/llm/gemini.py`**

```python
def classify_error(exc: Exception) -> LLMError:
    """Public wrapper around _classify_error for other tools."""
    return _classify_error(exc)
```

**`core/tools/answer.py`**

```python
from core.llm.gemini import classify_error
...
except Exception as exc:
    log.exception("Answer tool failed")
    return classify_error(exc).spoken_message
```

Also use `config.MSG_LLM_INVALID_RESPONSE` for an empty response.

This yields:
- bad/expired key → `"My API key is not valid."`
- rate limit → `"I've reached my request limit. Try again later."`
- timeout → `"I couldn't reach my brain in time. Try again."`
- no network → `"I'm not connected to the internet."`
- model missing → `"My model is not available. Try again later."`
- unknown → network message (classifier fallback) rather than a raw exception.

**`core/tools/apps.py` — `open_app()`**

Replace the inline `title_re` block with:

```python
existing = connect_window(name, timeout=2.0)
if existing is not None:
    try:
        existing.top_window().set_focus()
        return f"{name} is already open — brought it to the front."
    except Exception:
        log.warning("Could not focus %s", name, exc_info=True)
        return f"{name} is already open, but I couldn't bring it to the front."
```

Then launch only when `existing is None`. This fixes the known Step 11 issue
without changing the return message for a normal launch.

**`core/tools/brightness.py`**

- Import `config`.
- On dependency or `set_brightness` failure, log details and return
  `config.MSG_BRIGHTNESS_UNSUPPORTED`.
- Keep clamping and the success line unchanged.

**`core/tools/volume.py`**

- Import `config`.
- On endpoint/`SetMasterVolumeLevelScalar` failure, log details and return
  `config.MSG_AUDIO_UNAVAILABLE`.
- Keep clamping and success lines unchanged.

**`core/tools/notes.py`**

- Keep the existing constructor-failure message.
- If `audio is None` and `mic.last_capture_error` is set, return
  `config.MSG_MIC_ERROR`; otherwise return the current "didn't hear anything"
  line.
- Add the optional `configure(state_machine=...)` stop check from Stage 4.

**`core/tools/timers.py`**

- Already covered in Stage 5. Confirm the timer manager speaks through the
  SPEAKING state and that the alert is published even if speaking fails.
- Timers remain in-memory by design (Step 9 requires survival while the HUD stays
  open, not across restarts). No timer files are created.

**Tests**

- `test_answer.py` additions: bad key/rate limit/network/generic.
- `test_apps.py` additions: case-insensitive focus; focus failure does not launch.
- `test_brightness.py::test_unsupported_display_message`.
- `test_volume.py::test_missing_audio_endpoint_message`.
- `test_notes.py::test_voice_note_mic_capture_failure_says_mic_error`.

**Checkpoint:** every tool failure the guide names has a short spoken line and a
HUD status; raw exceptions stay in the log.

---

### Stage 7 — HUD clarity

**`ui/hud.py`**

`_handle_message()`:

```python
text = event.text or ""
if event.slot == "heard":
    self._heard = text
else:
    self._status = text
self._lbl_status.configure(
    text_color=(
        config.HUD_COLOR_ERROR if event.kind == "error"
        else config.HUD_COLOR_TEXT_BRIGHT
    )
)
self._update_text()
```

- Keep `RecognitionEvent` behaviour (it already fills the heard line).
- The final spoken line is published by the loop as a status event, so the user
  sees tool results and failures, not only what was heard.
- Do not change layout, ring animations, confirmation panel geometry, or focus
  behaviour.
- Crash reporting is installed by `CrashReporter`; no duplicate Tk override in
  `HUD`.

**Verification**

- `tests/wizard_smoke.py` must still pass.
- Manual: an LLM answer, a tool success, and a tool error each appear on line 2;
  the heard text stays on line 1.

---

### Stage 8 — Documentation, manual verification, regression

**`STEP12_MANUAL_TESTING.md`** (new)

Write it in the style of `STEP11_MANUAL_TESTING.md`, with the full matrix in
§10 below. Include the exact expected spoken text and HUD text, plus the folder
and clean-exit checks.

**`README.md`**

Add or update:

- Exact folders:
  - command log: `%APPDATA%\Jarvis\commands.jsonl`
  - settings: `%APPDATA%\Jarvis\settings.json`
  - calibration: `%APPDATA%\Jarvis\calibration.json`
  - voice notes: project `voice notes/*.mp3`
  - cues: `%APPDATA%\Jarvis\cues\`
- A short "Errors and stopping" section:
  - the hotkey always sleeps Jarvis and stops speech/pending confirmation;
  - the HUD shows the error reason and Jarvis says it aloud;
  - microphone, network, key, rate-limit and brightness failures have distinct
    messages;
  - timers keep running while the HUD is open but do not survive a restart.
- Troubleshooting rows for no microphone, no internet, invalid/expired key,
  rate limit, and hotkey conflicts.

**`BUILD_PROGRESS.md`**

After implementation:

- Update the current-status block: Steps 1–12 complete, Step 13 not started.
- Add a Step 12 section with:
  - file table;
  - checkpoints;
  - test count;
  - deviations;
  - manual verification summary;
  - known limitations (blocking capture/request interruption).
- Update the test count in the baseline line.

**Final commands**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tests\wizard_smoke.py
```

**Commit**

```
Step 12: Hardening and error handling pass
```

---

## 8. Behavioural specification

### 8.1 Failure → message → recovery matrix

| Failure | Detection | Spoken line | HUD line | Recovery / state |
|---|---|---|---|---|
| No microphone at startup | `MicrophoneSource` construction fails | `MSG_MIC_ERROR` when a capture is attempted | error status | `UnavailableMicrophoneSource`; app starts; wizard/self-check reports the failure |
| Mic unplugged mid-run | `get_command` → `MIC_ERROR` | `MSG_MIC_ERROR` once | error status once | 2 s backoff; retries; flag clears on recovery |
| Mic failure during confirmation | `capture_confirmation` → `MIC_ERROR` | `MSG_MIC_ERROR` | error status | confirmation cleared; plan not executed; returns to LISTENING |
| No internet during recognition | `operation_timeout` → `RequestError`/socket | `MSG_SERVICE_FAILURE` (cooldown) | error status | stays LISTENING; retries next cycle |
| No internet during LLM | `NetworkError`/`TimeoutError` | `MSG_LLM_NETWORK` / `MSG_LLM_TIMEOUT` | error status | returns to LISTENING; no plan executed |
| Bad/expired key | `BadKeyError` | `MSG_LLM_BAD_KEY` | error status | returns to LISTENING; key can be fixed in settings |
| Rate limit | `RateLimitError` | `MSG_LLM_RATE_LIMIT` | error status | returns to LISTENING; retry later |
| Missing key | `MissingKeyError` | `MSG_LLM_MISSING_KEY` | error status | returns to LISTENING; wizard/settings |
| `answer` tool key/network/rate failure | classifier | same distinct messages | error status | tool returns a string; executor continues/stops per result |
| LLM unexpected exception | catch-all | `MSG_LLM_INVALID_RESPONSE` | error status | loop stays alive |
| Tool exception | executor catch | `Error: <tool> failed. Check the log for details.` | error status | loop returns to LISTENING; no crash |
| App not found | `open_app` resolve fails | `Error: could not find '<name>' on this PC.` | error status | app remains open |
| Existing app focus fails | `connect_window`/`set_focus` | `<name> is already open, but I couldn't bring it to the front.` | error status | no duplicate launch |
| Display without brightness support | `sbc.set_brightness` raises | `MSG_BRIGHTNESS_UNSUPPORTED` | error status | app usable |
| No audio output endpoint | pycaw endpoint fails | `MSG_AUDIO_UNAVAILABLE` | error status | app usable |
| Confirmation timeout | state-machine timer | `MSG_CONFIRM_TIMEOUT` | panel hidden; status line | no execution; pending plan cleared |
| HUD button yes/no | `answer_queue` | plan result / `REFUSE_CANCELLED` | panel hidden; status line | executes or refuses |
| Hotkey during confirmation | state SLEEPING | sleep cue; speech cancelled | panel hidden | confirmation/plan cleared |
| Unexpected loop exception | `_run` guard | `MSG_INTERNAL_ERROR` (throttled) | error status + ERROR flash | state recovered to LISTENING; 1 s backoff |
| Unexpected Tk/thread exception | `CrashReporter` | `MSG_INTERNAL_ERROR` (throttled) | error status + ERROR flash | app continues |
| Log folder missing | logger mkdir | none | none | log file created |
| TTS unavailable | `Feedback` construction fails | none possible | `MSG_TTS_UNAVAILABLE` | `NullFeedback`; no SPEAKING state |

### 8.2 Confirmation lifecycle

```
ConfirmEvent published + question spoken + sm.set_confirmation(10 s)
  → loop LISTENING, drains stale button answers
  → cue + 1 s hold-off
  → capture window (4 s start / 6 s phrase)
       voice yes/no → resolve
       button yes/no/cancelled → resolve after the current capture returns
       unclear → keep listening
       silence → keep listening until timeout
       MIC_ERROR → abort, speak mic message, clear plan
       SERVICE_FAILURE ×2 → abort, speak service message, clear plan
  → timeout (10 s): answer = no, speak MSG_CONFIRM_TIMEOUT, clear plan
  → resolution: publish ConfirmClearedEvent, execute only on yes, speak result
  → sleep at any point: clear confirmation, hide panel, do not execute
```

### 8.3 Startup degradation matrix

| Missing/broken component | Fallback | User sees |
|---|---|---|
| Microphone/PyAudio | `UnavailableMicrophoneSource` | HUD error + wizard/self-check mic FAIL |
| TTS engine/audio output | `NullFeedback` | HUD "Voice output is unavailable." |
| Hotkey preferred key | next `HOTKEY_ALTERNATIVES` | HUD footer updates + fallback message |
| All hotkeys | none | warning dialog + footer "unavailable — open settings" |
| LLM provider construction | keep existing / catch | internal error status; commands still reach the loop |
| Wizard failure | skip wizard | startup warning; gear still available |
| Loop start failure | none | internal error status; app remains open |

### 8.4 Folder layout

```
%APPDATA%\Jarvis\
  commands.jsonl     command log (created if missing)
  settings.json      hotkey + provider
  calibration.json   microphone energy threshold
  cues\              wake.wav / sleep.wav / error.wav

<project>\voice notes\
  voice_note_YYYYMMDD_HHMMSS.mp3
```

Timers are in memory only; they survive while the HUD is open and are cancelled on
exit. No timer files are written.

---

## 9. Test plan

### 9.1 New/edited unit tests

| File | Tests |
|---|---|
| `tests/test_crash.py` (new) | report publishes one error event; report never raises; failing publisher/feedback is swallowed; speech is throttled. |
| `tests/test_main.py` (new) | hotkey preferred succeeds (no save); fallback succeeds and persists; all alternatives fail → `None`. |
| `tests/test_listener.py` | unavailable mic; `last_capture_error`; MIC_ERROR spoken once; guarded iteration recovers state; no feedback → no SPEAKING; confirmation button yes; button cancelled; timeout line; mic-error abort; sleep abort; stale answer ignored. |
| `tests/test_llm_processor.py` | failed call clears `last_plan`; empty-speech plan still executes; sleep before authorize/execute; empty results normalize; `cancel_pending`. |
| `tests/test_executor.py` | cancel confirmation hides panel; stale answers drained; tool exception sanitized. |
| `tests/test_state_machine.py` | sleep callback exception does not break transition; toggle survives callback exception. |
| `tests/test_timers.py` | LISTENING → SPEAKING on fire; sleeping speaks without state change; shutdown clears timers. |
| `tests/test_feedback.py` | stop cancels first; NullFeedback public methods are safe. |
| `tests/test_answer.py` | bad key, rate limit, network, generic failures use distinct messages. |
| `tests/test_apps.py` | existing window focused case-insensitively; focus failure does not launch a duplicate. |
| `tests/test_brightness.py` | unsupported display message. |
| `tests/test_volume.py` | missing audio endpoint message. |
| `tests/test_notes.py` | mic capture failure says microphone error; optional sleep cancellation. |
| `tests/test_logger.py` | missing parent directory created. |
| `tests/test_recognizer.py` | operation timeout configured. |

### 9.2 Regression expectations

- All 235 existing tests stay green without weakening assertions.
- Expected new tests: ~35–40.
- Expected total: **~270–275 passed**.
- `tests/wizard_smoke.py` still passes.
- Runtime should remain roughly 30–40 s.

### 9.3 Test technique notes

- Never use a real microphone, network, TTS engine, or pywinauto window in unit
  tests. Use `MagicMock`/fakes and monkeypatch the module under test.
- For confirmation tests, inject a fake `answer_queue`, fake feedback, fake LLM
  processor, and a real `StateMachine`; monkeypatch `time.sleep` only when the
  test does not depend on the timeout timer.
- For the timeout test, set a short real confirmation timeout (0.05–0.1 s) and a
  fake capture that sleeps slightly longer.
- For `answer` classification tests, reuse `google.api_core.exceptions`
  (`PermissionDenied`, `TooManyRequests`, `DeadlineExceeded`) or a
  `ConnectionError`.
- For `brightness`, patch `sys.modules["screen_brightness_control"]` because the
  import is lazy.
- For `volume`, monkeypatch `volume._get_volume_interface` to raise.
- For timer tests, call `_fire()` directly with a `_TimerRecord` where practical;
  keep the existing short real-timer test.

---

## 10. Manual verification checklist

Create `STEP12_MANUAL_TESTING.md` with these sections and the exact expected
messages.

### A. Failure injection

| # | Force | Steps | Expected |
|---|---|---|---|
| A1 | No microphone at startup | Disable the default input device in Windows Sound settings, launch `run.bat` | App starts; HUD shows the mic error; session/wizard mic check is FAIL; no crash; re-enable and retry |
| A2 | Mic unplugged mid-run | Wake Jarvis, unplug the USB mic, speak | One `"I can't access the microphone."` (spoken + HUD), 2 s backoff, app stays alive; replug and verify a command works |
| A3 | No internet during recognition | Disconnect Wi-Fi/Ethernet, wake, speak a sentence | `"I can't reach the speech service. Check your connection."`; no hang beyond the recognition timeout; reconnect and retry |
| A4 | Bad key | Set `invalid-key` directly with `python -c "from core.secrets import set_key; set_key('invalid-key')"`, wake, speak a command | `"My API key is not valid."`; no stale plan runs; restore the key in settings |
| A5 | Expired/revoked key | Use a revoked key in settings/credential manager, speak a command | Same bad-key message; no crash |
| A6 | Rate limit | Use a key with exhausted quota (or make many rapid requests), speak a command | `"I've reached my request limit. Try again later."`; no stale plan runs |
| A7 | Missing key | Delete the key, wake, speak | `"I need an API key before I can answer."`; wizard/self-check points at the key |
| A8 | Tool exception | Console one-liner: build an `Executor` with a handler that raises, call `_execute_step` | Returns/speaks `Error: <tool> failed. Check the log for details.`; raw exception only in the log |
| A9 | App not found | Say "open blender" on a machine without Blender | `"Error: could not find 'blender' on this PC."`; app usable |
| A10 | Brightness unsupported | On a display without DDC/CI, say "set brightness to 50 percent" | `"I can't control the brightness on this display."`; no traceback spoken |
| A11 | No audio output endpoint | Disable the output device, say "set volume to 30 percent" | `"I can't find an audio output device."`; app usable |
| A12 | Log folder missing | Delete `%APPDATA%\Jarvis` (keep the credential), launch, issue a command | Folder is recreated; `commands.jsonl` is written; no silent loss |
| A13 | TTS unavailable | (Unit test / temporarily break pyttsx3) launch | HUD says voice output is unavailable; app still listens/shows; no SPEAKING hang |

### B. Stop mechanism

| # | Force | Expected |
|---|---|---|
| B1 | Hotkey during a long spoken reply | Audio stops within ~0.5 s; state SLEEPING; no further speech |
| B2 | Hotkey with queued speech | Queue is cleared; nothing after the cut |
| B3 | Hotkey with a confirmation panel open | Panel hides; nothing executes; next command works; pending plan cleared |
| B4 | HUD No button | Panel hides; refusal spoken; nothing executes |
| B5 | HUD Yes button | Panel hides; plan executes; result spoken and shown |
| B6 | Voice "no"/"cancel" | Same as HUD No |
| B7 | Voice "yes" | Same as HUD Yes |
| B8 | Confirmation timeout (10 s) | Panel hides; `"No answer, so I cancelled it."`; nothing executes |
| B9 | Hotkey while the LLM is thinking | After the request returns, no tool runs and nothing is spoken; state remains SLEEPING |
| B10 | Unclear confirmation answer | Jarvis keeps listening; timeout eventually cancels and speaks the timeout line |

### C. Timers, notes, folders, exit

| # | Check | Expected |
|---|---|---|
| C1 | Set a 10 s timer while LISTENING | Jarvis speaks the alert in SPEAKING state; does not transcribe itself; returns to LISTENING |
| C2 | Timer while SLEEPING | Alert is spoken; state stays SLEEPING (mic closed) |
| C3 | Voice note | Saves a timestamped MP3 in the project `voice notes\` folder; no text file |
| C4 | Voice note with mic dead | Spoken microphone error; no empty file |
| C5 | Command log | Appends one JSON line per cycle in `%APPDATA%\Jarvis\commands.jsonl` |
| C6 | Settings/calibration | Still in `%APPDATA%\Jarvis\settings.json` and `calibration.json` |
| C7 | Cues | `wake.wav`, `sleep.wav`, `error.wav` exist under `%APPDATA%\Jarvis\cues\` |
| C8 | Clean exit | Close the HUD during speech and during a confirmation; process exits within ~5 s; no orphan `python.exe` in Task Manager; log line "JARVIS shut down cleanly." |
| C9 | Restart | All folders/files still present; wizard is skipped; hotkey works |

### D. Normal regression

- "open Chrome and search for YouTube" works.
- "set the volume to 30 percent" works.
- "set a five minute timer" works.
- "close Notepad" asks for confirmation (voice and buttons).
- "what time is it" speaks the time.
- "record a voice note" saves an MP3.
- "play / pause / next / previous" works.
- Session mode still shows the three PASS/FAIL rows.
- `pytest -q` green.

---

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Clearing `last_plan` breaks a caller that relied on the previous plan | Only `_LlmWithExecutor` reads it; tests cover success and failure paths. |
| State guard cancels a legitimate plan because the state changed transiently | The wrapper only rejects non-PROCESSING states; the loop sets PROCESSING before capture and only the hotkey/loop changes it. ERROR flashes do not occur during normal processing. |
| HUD button answer arrives after the timeout | Stale answers are drained at the start of every confirmation; a late answer cannot affect the next one. |
| Confirmation timeout line is skipped if the state machine timer fires before the handler starts | In practice the handler starts immediately after `authorize()`; the handler also treats `resolve_event` set with no answer as a timeout. Document the edge. |
| Button response latency up to 4 s | The capture window is 4 s; button answers are checked before and after each capture. Document that voice remains the fastest path. |
| Blocking `Microphone.listen` cannot be interrupted | Result discard + wake-id check + state guard; documented. Max wait is the phrase/timeout limits. |
| Blocking Gemini call cannot be interrupted | No action is executed after it returns because of the state guard; speech is suppressed by the CAS. |
| Thread pool/Tk hooks interfere with the default exception handler | `CrashReporter` logs and delegates nothing; it is guarded and re-entrancy-safe. |
| NullFeedback hides a real TTS problem | A clear HUD message is shown and the failure is logged; the gear/settings can be used after fixing the system. |
| Automatic hotkey fallback surprises the user | Persist the new key and show/speak `MSG_HOTKEY_FALLBACK`; the footer updates. |
| Hotkey fallback save fails | The key works for this session; the save failure is logged and the footer still updates. |
| Loop recovery CAS fights the hotkey | Only CAS PROCESSING/SPEAKING → LISTENING; SLEEPING is never changed. |
| Timer transition leaves SPEAKING if no feedback finishes | Transition only when feedback is available; NullFeedback is never considered available. |
| Timer fires during PROCESSING/SPEAKING | Speak without a state change; mic is not capturing in those states. |
| Error reporter speech spams | 30 s speech cooldown; HUD events may still update. |
| Clean exit blocked by a capture/TTS call | Bounded joins; daemon threads; process exits. Document the ~5 s worst case. |
| Longer test suite | New tests are fakes/units; expected +5–10 s total. |
| Scope creep | Every change maps to a Step 12 bullet or a P0 bug found while auditing it; no new tools, schemas, UI, or providers. |

---

## 12. Out of scope

- Interrupting a blocking `Microphone.listen()` or Gemini HTTP request mid-call.
  The result is discarded and no action runs; true cancellation is a larger async
  rewrite.
- Replacing `SpeechRecognition`/Google with another recognizer.
- Implementing NVIDIA NIM (still a stub).
- Adding `cancel_timer` as a voice command (the API exists; not required here).
- Conversation memory / multi-turn context.
- Webcam/gesture input, MCP servers.
- HUD redesign, new animations, new settings.
- Step 13 packaging, pinned requirements, clean-install test, final README.
- The usability study, questionnaire, report, slides.
- An automated failure-injection harness beyond unit tests and the manual guide
  (the build guide forbids extra evaluation tooling beyond the command log).

---

## 13. Definition of done

- [ ] `pytest -q` green with ~270+ tests; no existing test weakened.
- [ ] `tests/wizard_smoke.py` still passes.
- [ ] No-mic, mic-unplugged, no-internet, bad/expired key, rate-limit, tool
      exception, app-not-found, unsupported-brightness, and no-audio-endpoint
      failures each produce a clear spoken + HUD message and a usable state.
- [ ] The listening loop survives an unexpected exception and recovers to
      LISTENING; the HUD shows an error; the log has the traceback.
- [ ] The hotkey stops speech, clears queued speech, cancels a pending
      confirmation, and prevents a plan from executing after the LLM returns.
- [ ] HUD Yes/No buttons work alongside voice; stale answers cannot leak into the
      next confirmation.
- [ ] Confirmation timeout hides the panel, speaks a clear line, and executes
      nothing.
- [ ] `last_plan` is cleared on every failed LLM call; a failed call cannot rerun
      the previous plan.
- [ ] A valid plan with empty speech still executes; an empty tool result cannot
      leave Jarvis stuck in SPEAKING.
- [ ] `open_app` focuses an existing window case-insensitively and never launches
      a duplicate on focus failure.
- [ ] `answer` uses the distinct bad-key/rate-limit/network/timeout messages.
- [ ] Timer speech transitions through SPEAKING when listening and is not
      self-transcribed.
- [ ] Logs, settings, calibration and cues live under `%APPDATA%\Jarvis\`; voice
      notes live in the project `voice notes\` folder; missing log folders are
      created.
- [ ] Closing the HUD cancels timers, confirmation, hotkey, loop and feedback in a
      guarded order; the process exits within ~5 s with no orphan.
- [ ] `STEP12_MANUAL_TESTING.md` covers every row in §10 and has been run on the
      Windows laptop.
- [ ] `BUILD_PROGRESS.md` and `README.md` updated.
- [ ] One commit: `Step 12: Hardening and error handling pass`.
