# Step 13 — Packaging and Documentation

**Status:** ✅ COMPLETE — implemented and verified; see `BUILD_PROGRESS.md` and
`STEP13_CLEAN_INSTALL.md`.  
**Depends on:** Steps 1–12 complete  
**Source of truth:** `JARVIS Step-by-Step Build Guide.md`, Step 13 (lines 176–185)  
**Target date:** 2026-12-13  
**Branch:** `dev`  
**Baseline verified today:** `pytest -q --collect-only` → **284 tests**; working tree
clean at `2cfb2fd`; Python **3.12.10** in `.venv`; `pip check` → no broken
requirements.

---

## 1. Goal

Make the project reproducible and usable by someone who has only this folder and
the README:

1. `requirements.txt` lists the exact package versions the project was tested
   with, including the MP3 encoder, so a fresh install cannot drift.
2. `README.md` covers everything a new Windows user needs: prerequisites, the
   exact setup commands, how to get a Gemini API key, first-run wizard, hotkey,
   every supported voice command with example phrases, session mode, where logs
   and notes go, privacy, tests, and troubleshooting for PyAudio, hotkey
   conflicts and rate limits.
3. `run.bat` starts the app from the project's virtual environment, explains what
   to do when the environment or dependencies are missing, and pauses on failure
   so a double-clicked window does not vanish.
4. A clean-install test is performed from scratch in a fresh virtual environment
   following only the README, and the result is recorded.

The guide's "Done when": **someone following only the README gets a working
Jarvis on a clean Windows user account**.

Step 13 adds no features, changes no runtime behaviour, and does not touch the
risk table, tool schemas, LLM prompt, HUD layout, or tests.

---

## 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| Pin depth | Pin the 15 top-level packages in `requirements.txt` to the versions in the working `.venv`; do not freeze the whole transitive tree. | Matches the guide ("requirements.txt with pinned versions that were tested") and stays readable. A full lockfile can be added later if transitive drift appears. |
| `pytest` location | Keep `pytest` in `requirements.txt`, pinned. | One install command for users and testers; no second file to explain. |
| Unused `requests` | Keep it pinned. | It was part of the tested environment and is already a transitive dependency; removing it is outside Step 13 and would change the tested set. |
| Python version | Recommend 64-bit **Python 3.12.x** (verified 3.12.10); state that 3.13+ needs a PyAudio build toolchain. | PyAudio has no pre-built wheel for newer versions; this caused the Step 1 environment problem. |
| Run script | Use the venv interpreter directly (`.venv\Scripts\python.exe`) instead of `activate.bat`. | Works even when activation is blocked by PowerShell policy or fails; the app still runs inside the venv. |
| PowerShell variant | Out of scope. | `run.bat` is the guide's example and works from Explorer, CMD and PowerShell. |
| Clean-install location | Temporary venv outside the project (`%TEMP%\jarvis-clean-venv`). | Proves the pinned list installs from PyPI without relying on the existing `.venv`. |
| Live GUI/mic test on a second Windows account | Documented as a manual checklist, not automated. | The agent cannot create/sign in to a clean Windows user account. Automated fresh-venv install + import + full test suite is the verifiable part. |

---

## 3. What already exists

- `requirements.txt` with all 15 package names, **unpinned**.
- `README.md` with setup, first-run wizard, session mode, settings, hotkey,
  errors, a short command list, folders, and 8 troubleshooting rows.
- `run.bat` that activates `.venv` and runs `main.py %*`.
- `run_tests.bat` that activates `.venv` and runs `pytest -q`.
- `BUILD_PROGRESS.md` with Steps 1–12 complete and an empty Step 13 heading.
- A working, tested application: 284 tests pass; `tests/wizard_smoke.py` passes.

Step 13 completes the packaging layer around this; it does not rebuild it.

---

## 4. Verified gaps

### 4.1 `requirements.txt` is unpinned

A fresh `pip install -r requirements.txt` today can install different versions from
those tested. Two packages in the tested environment (`customtkinter==6.0.0`,
`pyttsx3==2.99`) are recent; a future release could change behaviour.

### 4.2 README is missing required content

The guide requires these, and the current README lacks them or covers them only
partially:

- how to obtain a Gemini API key (Google AI Studio) and what to do with it;
- the complete supported-command list (all 13 tools) with example phrases,
  including brightness, volume up/down, reminders, general questions, media
  control, typing text, and multi-step commands;
- an explanation of confirmation for close/type actions and the 10 s timeout;
- the exact tested Python version and the 3.13+ PyAudio caveat;
- a privacy note (audio is sent to Google Speech Recognition; text goes to
  Gemini);
- the command to run the test suite;
- troubleshooting for PyAudio installation failure, keyring/Credential Manager,
  brightness unsupported and missing audio output;
- what "clean install" verification was performed.

### 4.3 `run.bat` is bare

It only checks `activate.bat`, then calls `python main.py %*`. If dependencies are
missing, the app fails with an import traceback and the window closes before the
user can read it. It also uses whatever `python` is first on `PATH` after
activation.

### 4.4 No clean-install verification

The project has only ever run in the original `.venv`.

---

## 5. Pinned versions (from the tested `.venv`)

```
SpeechRecognition==3.18.0
PyAudio==0.2.14
pyttsx3==2.99
keyboard==0.13.5
customtkinter==6.0.0
keyring==25.7.0
PyAutoGUI==0.9.54
pywinauto==0.6.9
pycaw==20260927
comtypes==1.5.0
screen-brightness-control==0.27.2
google-generativeai==0.8.6
lameenc==1.9.0
requests==2.34.2
pytest==9.2.0
```

`pip check` reports no broken requirements for this set.

---

## 6. File-by-file plan

| File | Type | Work |
|---|---|---|
| `requirements.txt` | rewrite | Exact pins from §5, one per line, with short section comments (speech, UI, Windows control, LLM, notes, tests). |
| `README.md` | rewrite | Full structure per §7: badges-free, prerequisites, setup, Gemini key, run, first run, hotkey/stop, commands table, confirmation, session mode, settings, folders, privacy, tests, clean-install verification, troubleshooting, project layout. Keep the existing accurate content. |
| `run.bat` | rewrite | `cd /d "%~dp0"`; check `.venv\Scripts\python.exe`; check key imports; clear remediation message + `pause`; run `main.py %*` through the venv interpreter; `pause` on non-zero exit. |
| `run_tests.bat` | tidy | Use the venv interpreter directly, same dependency pre-check pattern, keep PASS/FAIL output and pause. |
| `STEP13_CLEAN_INSTALL.md` | **new** | Exact commands, environment, date, install log summary, test counts, wizard smoke result, and the manual checks reserved for a clean Windows account. |
| `BUILD_PROGRESS.md` | edit | Mark Step 13 complete, add its section (pins, checkpoints, clean-install result, deviations), update the status block and test count. |
| `step 13 plan.md` | this file | Plan. |

No source modules, tests, config values, dependencies, or UI files change.

---

## 7. README target outline

1. **Title / one-line description**
2. **Prerequisites** — Windows 10/11, 64-bit Python 3.12.x, microphone, internet,
   Gemini API key, ~500 MB disk.
3. **Setup (from scratch)** — `py -3.12 -m venv .venv`, activation (CMD and
   PowerShell, with execution-policy note), `pip install -r requirements.txt`,
   verify with `run_tests.bat`.
4. **Get a Gemini API key** — Google AI Studio → Create API key → paste into the
   wizard; key is stored in Windows Credential Manager, never in the repo.
5. **Run** — `run.bat`, `python main.py`, `--session`; what starts (HUD, hotkey).
6. **First run** — five wizard steps, skippable, gear to finish later; first-run
   detection rule.
7. **Hotkey and stopping** — default Ctrl+Alt+J, fallback behaviour, universal
   stop semantics.
8. **Supported voice commands** — table of all 13 tools with 2–3 example phrases
   each, plus multi-step and conversational examples.
9. **Confirmation and safety** — close_app/type_text require yes/no; >3 steps
   force confirmation; voice or HUD buttons; 10 s timeout = cancelled; blocked
   tools never run.
10. **Session mode** — what the self-check reports and that it continues on
    failure.
11. **Settings** — key, mic recalibration, hotkey, provider.
12. **Where files are saved** — exact `%APPDATA%\Jarvis\` paths, project
    `voice notes\`, timer in-memory note.
13. **Privacy** — audio to Google Speech Recognition, command text to Gemini,
    no other uploads; logs are local JSONL.
14. **Tests** — `run_tests.bat` / `pytest -q`, expected 284+, wizard smoke command.
15. **Clean-install verification** — what was tested and what remains manual.
16. **Troubleshooting** — PyAudio build failure, no mic, no internet, missing/bad
    key, rate limit, hotkey conflict, TTS unavailable, keyring save failure,
    brightness unsupported, no audio output.
17. **Project layout** — short tree of `core/`, `ui/`, `tests/`, entry points.
18. **Known limitations** — blocking capture/request interruption, in-memory
    timers, NIM stub, Windows-only.

---

## 8. Implementation stages

### Stage 1 — Pin dependencies

- Read exact versions from `.venv` (`pip list --format=freeze`) and pin the 15
  top-level packages.
- Run `pip install -r requirements.txt` in the existing venv to confirm the pins
  are already satisfied.
- Run `pip check`.

**Checkpoint:** pinned file installs with no resolution changes and `pip check`
is clean.

### Stage 2 — Rewrite README

- Follow the outline in §7, reusing the accurate Step 12 content.
- Use the real messages from `config.py` in troubleshooting.
- Link to `STEP13_CLEAN_INSTALL.md` and the existing manual-test docs.
- Spell every path exactly.

**Checkpoint:** a reader can go from "no Python" to "HUD running" using only the
README.

### Stage 3 — Run scripts

- Rewrite `run.bat` with venv, dependency and failure handling.
- Align `run_tests.bat` with the direct-interpreter pattern.
- Test both scripts' failure paths by temporarily pointing them at a missing venv
  (or reading the logic) without breaking the real environment.

**Checkpoint:** double-clicking `run.bat` either starts Jarvis or explains exactly
what is missing and waits for a keypress.

### Stage 4 — Clean-install verification

```powershell
$clean = Join-Path $env:TEMP "jarvis-clean-venv"
py -3.12 -m venv $clean
& "$clean\Scripts\python.exe" -m pip install --upgrade pip
& "$clean\Scripts\python.exe" -m pip install -r requirements.txt
& "$clean\Scripts\python.exe" -m pip check
& "$clean\Scripts\python.exe" -m pytest -q
& "$clean\Scripts\python.exe" tests\wizard_smoke.py
```

Also verify `python -c "import main"` imports cleanly and that the six audio
modules import (`speech_recognition`, `pyaudio`, `pyttsx3`, `keyboard`,
`customtkinter`, `keyring`).

Record the versions, duration, test count and any warnings in
`STEP13_CLEAN_INSTALL.md`.

**Checkpoint:** pinned requirements install from PyPI into an empty venv and the
full suite is green there.

### Stage 5 — Progress log and final regression

- Update `BUILD_PROGRESS.md`: status block, Step 13 section, pinned list,
  clean-install result, deviations, known limitations.
- Run the project's own suite once more in `.venv`.
- Review `git diff` for accidental changes.

**Checkpoint:** docs match the repo; suite green; no runtime behaviour changed.

---

## 9. Acceptance checklist

- [ ] `requirements.txt` has exact pins for every top-level package used.
- [ ] README includes prerequisites, setup, Gemini key, first-run steps, hotkey,
      all supported commands with examples, session mode, folders, and
      troubleshooting for PyAudio, hotkey conflicts and rate limits.
- [ ] README mentions the tested Python version and the 3.13+ PyAudio caveat.
- [ ] `run.bat` starts the app from `.venv` and explains missing prerequisites.
- [ ] `run_tests.bat` still runs the suite and reports pass/fail.
- [ ] Fresh venv install from pins succeeds; `pip check` clean.
- [ ] `pytest -q` → 284 passed in the fresh venv.
- [ ] `tests/wizard_smoke.py` passes in the fresh venv.
- [ ] `STEP13_CLEAN_INSTALL.md` records the verification.
- [ ] `BUILD_PROGRESS.md` marks Step 13 complete.
- [ ] No source, test, config or UI changes.

---

## 10. Commit

```
Step 13: pin dependencies, finalize README and verify clean install
```
