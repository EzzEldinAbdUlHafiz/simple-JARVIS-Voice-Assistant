# JARVIS Voice Assistant

A JARVIS-inspired personal voice assistant for Windows, written in Python for an
HCI course project. Phase 1 is voice only: press a global hotkey, speak a
command, and Jarvis carries it out and talks back. A small always-on-top HUD
shows what was heard, what Jarvis is doing, and any confirmation request.

## What it can do

- Open and close applications ("open Chrome", "close Notepad").
- Set or adjust system volume and screen brightness.
- Search the web in your default browser.
- Set timers and reminders that speak when they fire.
- Tell the time and date, and answer short general questions with Gemini.
- Record voice notes to MP3, control media playback, and type text into Notepad
  or Word (with confirmation).
- Run several steps from one sentence ("open Chrome and search for YouTube").

Unsafe actions are confirmation-gated, and the global hotkey always stops
speech, pending confirmations, and anything that has not executed yet.

---

## Prerequisites

| Requirement | Details |
|---|---|
| Windows | Windows 10 or Windows 11 |
| Python | **64-bit Python 3.12.x** (built and tested with 3.12.10). Python 3.11 may work but was not verified. Python 3.13+ has no pre-built PyAudio wheel, so you would need Microsoft C++ Build Tools. |
| Microphone | Any working input device; used for commands, wizard checks and voice notes |
| Speakers / headphones | For spoken replies and audio cues |
| Internet | Google Speech Recognition turns speech into text; Gemini interprets commands and answers questions |
| Gemini API key | Free key from Google AI Studio (see below) |
| Disk space | About 500 MB for the virtual environment |

`PyAudio` is the only dependency that commonly fails to install. If
`pip install -r requirements.txt` stops at PyAudio, see
[Troubleshooting](#troubleshooting).

---

## Setup from scratch

1. Install 64-bit Python 3.12 from
   [python.org](https://www.python.org/downloads/windows/) and tick
   **Add python.exe to PATH**.
2. Open **PowerShell**, **Command Prompt**, or Windows Terminal in this project
   folder.
3. Create the virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   ```

4. Activate it (optional — `run.bat` uses the environment directly):

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   In Command Prompt use `.venv\Scripts\activate.bat` instead. If PowerShell
   refuses to run `Activate.ps1`, either run
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or skip
   activation and keep using `.\.venv\Scripts\python.exe` for every command.

5. Install the pinned dependencies:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   The versions in `requirements.txt` are exactly the ones this build was
   tested with. A clean install takes a few minutes.

6. *(Optional)* Check the installation:

   ```powershell
   .\run_tests.bat
   ```

7. Start Jarvis:

   ```powershell
   .\run.bat
   ```

   You can also run `.\.venv\Scripts\python.exe main.py` directly.

### Get a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey) and sign in
   with a Google account.
2. Choose **Create API key** and copy the key.
3. Paste it into the first-run wizard (or the HUD gear → **API key** tab).
   Jarvis tests the key before saving it.

The key is stored in **Windows Credential Manager** (service `jarvis`, user
`gemini_api_key`), never in a project file. Gemini's free tier has per-minute and
per-day request limits; if you hit them Jarvis says
*"I've reached my request limit. Try again later."*

---

## Run

```powershell
.\run.bat                 # normal launch
.\run.bat --session       # skip the wizard and run a quick self-check
```

`run.bat` finds the project's `.venv`, checks that the main dependencies are
installed, starts `main.py`, and pauses on an error so the window does not close
before you can read the message. No manual activation is needed.

Jarvis starts **sleeping** with the HUD in the bottom-right corner. Press the
hotkey to wake it.

If the virtual environment or dependencies are missing, `run.bat` prints the
exact commands to run and waits for a keypress.

### Run without Python (`JARVIS.exe`)

A single portable `JARVIS.exe` (~84 MB) is published on the project's GitHub
**Releases** page. Download it, double-click it, and the full assistant runs —
no Python or virtual environment needed. First launch shows the same setup
wizard; settings and the API key live in the same places as the source version,
and voice notes are saved to a `voice notes\` folder **next to the exe**.

Two notes: the exe needs ~5–10 s to unpack before the HUD appears, and because
it is unsigned, SmartScreen shows "Windows protected your PC" on first run —
choose *More info → Run anyway*.

To build the exe yourself, see `PACKAGING.md`.

---

## First run

On the first launch, if no API key or no microphone calibration is saved, the
five-step setup wizard appears:

1. **API key** — paste the Gemini key; Jarvis sends one tiny test request and
   saves it only if it works.
2. **Microphone check** — say a sentence and see the recognised text.
3. **Noise calibration** — stay quiet for one to two seconds; the microphone
   threshold is stored.
4. **Hotkey test** — press the hotkey. If it is taken, pick an alternative.
5. **Voice test** — Jarvis speaks one line and asks you to confirm you heard it.

Every step reports **PASS** or **FAIL** with a reason. You can skip the wizard,
but Jarvis will have limited functionality until the key and calibration are
done. The wizard appears again on later launches while either is missing; the
HUD gear can finish setup at any time.

After the wizard, the hotkey is registered and the listening loop starts.

---

## Daily use

1. Press **Ctrl+Alt+J**. Jarvis plays a short chime and starts listening.
2. Speak a command. The HUD shows what was heard while Jarvis thinks.
3. Jarvis speaks the result (and may show it on the HUD).
4. The HUD line clears back to listening. Press the hotkey again to sleep.

If a command needs confirmation, the HUD shows **Yes** and **No** buttons while
Jarvis asks the question aloud. Answer by voice ("yes" / "no") or click a button.

---

## Hotkey

- Default: **Ctrl+Alt+J** — toggles sleeping ↔ listening.
- Alternatives used automatically when the default is owned by another app:
  `Ctrl+Shift+J`, `Alt+Shift+J`, `Ctrl+Alt+K`.
- The first working key is saved to `settings.json` and announced aloud.
- Change it in the HUD gear → **Hotkey**. The new key is tested and applied live;
  if registration fails, the old key is restored.

The hotkey is the universal stop:

- clears queued and in-flight speech;
- hides a pending confirmation and cancels that plan;
- discards any plan that has not started executing;
- drops a capture that finishes after the press.

A microphone capture or a Gemini request already in flight cannot be aborted
mid-call; its result is ignored when it returns.

---

## Supported voice commands

Speak naturally. Gemini maps your sentence to the fixed tool set; you do not need
exact wording.

| Tool | Example phrases | Notes |
|---|---|---|
| Open app | "open Chrome", "launch Notepad", "open Spotify" | Friendly names: Chrome, Word, Notepad, Calculator, Spotify. Other names are looked up on `PATH`. An app that is already open is brought to the front instead of duplicated. |
| Close app | "close Notepad", "exit Chrome", "quit Word" | **Confirmation required.** Checks that a matching window is running first. |
| Set volume | "set the volume to 30 percent", "volume 75" | Clamped to 0–100. |
| Adjust volume | "turn the volume up by 10 percent", "lower the volume by 20" | Relative change. |
| Set brightness | "set brightness to 50 percent", "dim the screen to 30 percent" | Clamped to 0–100; unsupported displays get a clear message. |
| Web search | "search the web for tomorrow's weather", "Google the best pizza near me" | Opens the default browser. |
| Timer | "set a 5 minute timer", "set a timer for 30 seconds" | Speaks and shows an alert when it fires; several can run at once. |
| Reminder | "remind me in 10 minutes to take a break" | Accepts fractional minutes, e.g. "in half a minute". |
| Time / date | "what time is it", "what's today's date" | Reads the system clock. |
| Answer | "what is the capital of France", "explain photosynthesis in one sentence" | Short Gemini answer, spoken. |
| Voice note | "record a voice note", "take a note" | Records until you pause (~1.5 s, up to 10 s), then saves a timestamped MP3. The note is discarded if you stop Jarvis while it records. |
| Media control | "play", "pause", "next track", "previous track" | Sends the Windows media keys to the active player. |
| Type text | "type hello world into Notepad", "write the meeting notes in Word" | **Confirmation required.** Notepad is preferred; Word is best effort. |

Multi-step commands work too: *"open Chrome and search for YouTube"* runs
`open_app` then `web_search`.

Greetings and simple chat ("hello", "thank you") get a short spoken reply and no
tool action.

---

## Confirmation and safety

- The risk table in `config.py` is authoritative; the language model never
  decides risk.
- `close_app` and `type_text` always ask **"yes or no"** first.
- Any plan with more than **3 steps** is also confirmed, whatever the tools are.
- You can answer by voice or with the HUD buttons.
- **10 seconds** without an answer counts as **no**: the panel hides, nothing
  runs, and Jarvis says *"No answer, so I cancelled it."*
- Unknown or blocked tools are refused, not guessed.
- The hotkey stops everything described above.

---

## Session mode

For usability sessions or quick checks:

```powershell
.\run.bat --session
```

Session mode skips the wizard and runs a self-check instead:

1. **API key** — one tiny Gemini request.
2. **Microphone** — one short capture.
3. **Hotkey** — registration of the configured key.

Each check prints **PASS** or **FAIL** with the exact reason on the HUD. Jarvis
continues to the normal HUD even if a check fails, so a failed check never blocks
the session.

---

## Settings

Click the **⚙** gear on the HUD while Jarvis is sleeping:

| Tab | What it does |
|---|---|
| **API key** | Test and save a new key, or remove the saved key |
| **Microphone** | Recalibrate the noise threshold (Jarvis is put to sleep first) |
| **Hotkey** | Pick and test a new hotkey; applied immediately with rollback on failure |
| **Provider** | Gemini is active; NVIDIA NIM is listed but not implemented yet |

Settings are written to `%APPDATA%\Jarvis\settings.json`; the key stays in
Windows Credential Manager.

---

## Where files are saved

| File | Location |
|---|---|
| Command log | `%APPDATA%\Jarvis\commands.jsonl` (one JSON line per command cycle) |
| Settings | `%APPDATA%\Jarvis\settings.json` |
| Microphone calibration | `%APPDATA%\Jarvis\calibration.json` |
| Audio cues | `%APPDATA%\Jarvis\cues\wake.wav`, `sleep.wav`, `error.wav` |
| Voice notes | `<project>\voice notes\voice_note_YYYYMMDD_HHMMSS.mp3` (next to `JARVIS.exe` in the packaged exe) |
| API key | Windows Credential Manager, service `jarvis` |

Timers live in memory only: they keep running while the HUD is open and are
cancelled when you close it. They do not survive a restart. The log, settings and
calibration folders are created automatically if missing.

To reset Jarvis completely, close it, delete `%APPDATA%\Jarvis`, remove the
`jarvis` / `gemini_api_key` entry in Windows Credential Manager (or use the gear),
and optionally delete the project `voice notes\` folder.

---

## Privacy

- Recorded speech is sent to **Google Speech Recognition** to be transcribed.
- Command text (and questions for the `answer` tool) is sent to **Google
  Gemini**.
- The `answer` tool and the command interpreter both use your Gemini key.
- The command log, settings, calibration and voice notes stay on this PC.
- The microphone is only open while Jarvis is listening (wake to sleep), during a
  voice note, during a confirmation, or during a wizard/session microphone check.

No analytics or telemetry are sent anywhere else.

---

## Running the tests

```powershell
.\run_tests.bat
```

or directly:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Expected: **286 passed** (at the time of this build). Warnings about
`google.generativeai` end-of-support and `audioop` deprecation are expected.

The GUI smoke test builds the wizard and settings windows hidden:

```powershell
.\.venv\Scripts\python.exe tests\wizard_smoke.py
```

Expected output: `Wizard smoke test passed.`

Demos for individual layers (state machine, listener, feedback, LLM, HUD) are in
`demo_state_machine.py`, `demo_listener.py`, `demo_feedback.py`, `demo_llm.py`
and `tests/hud_demo.py`.

---

## Clean-install verification

The pinned requirements were installed into a brand-new virtual environment and
the full test suite, import check and wizard smoke test were run there. The exact
commands, versions and results are recorded in
[`STEP13_CLEAN_INSTALL.md`](STEP13_CLEAN_INSTALL.md).

The remaining manual step — signing in to a completely fresh Windows user account
and following this README end to end with a real microphone and Gemini key — is
listed there as a checklist, because it needs interactive access to the desktop.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `pip install` fails at **PyAudio** | Python 3.13/3.15, 32-bit Python, or no wheel for your version | Install **64-bit Python 3.12.x**, recreate `.venv`, retry. If you must use another version, install Microsoft C++ Build Tools and `pip install --upgrade pip` first. |
| `Activate.ps1 cannot be loaded` | PowerShell execution policy | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or skip activation and use `run.bat`. |
| Double-clicked `run.bat` closes instantly | Missing venv or dependency, app crashed | Run it from a terminal to read the message; `run.bat` pauses on errors. |
| `I can't access the microphone.` | Device disabled, unplugged, or in use | Re-enable it in **Settings → System → Sound**; close the other app; replug. Test with `mic_test.py`. |
| `I can't reach the speech service.` | No internet or Google unreachable | Reconnect; check a browser; retry. |
| `I need an API key before I can answer.` | No saved key | Gear → **API key**, or run the wizard again. |
| `My API key is not valid.` | Key revoked or pasted incorrectly | Create a new key in Google AI Studio and test it in settings. |
| `I've reached my request limit.` | Free-tier Gemini quota exhausted | Wait for the quota reset or use another key. |
| Hotkey does nothing | The key is owned by another application | Jarvis falls back automatically and says which key it chose. Otherwise choose another key in settings. |
| `Voice output is unavailable.` on the HUD | TTS engine or audio output failed | Check the Windows default output device and installed voices; restart Jarvis. Text still appears on the HUD. |
| `The key works but could not be saved` | Windows Credential Manager problem | Retry; check Credential Manager permissions; run once from your own user account (not a restricted service). |
| `I can't control the brightness on this display.` | Monitor/DDC does not support software brightness | Use the monitor's own controls; volume and other commands still work. |
| `I can't find an audio output device.` | No active playback endpoint | Re-enable an output device in Windows Sound settings. |
| Voice note says `I can't access the microphone.` | Mic failed during recording (not silence) | Check the device and retry. |
| Hotkey works but nothing is transcribed | No internet, or speech service temporarily down | Check the connection; Jarvis speaks the service-failure message. |

See `STEP12_MANUAL_TESTING.md` for the full forced-failure matrix and
`STEP11_MANUAL_TESTING.md` for wizard/settings checks.

---

## Project layout

```
jarvis/
  main.py                  entry point: wiring, startup, shutdown
  config.py                all constants, risk table, messages, paths
  run.bat                  launcher (venv + dependency check)
  run_tests.bat            test launcher
  requirements.txt         pinned dependencies
  core/
    listener.py            microphone, listening loop, confirmation capture
    recognizer.py          Google Speech Recognition wrapper
    feedback.py            text-to-speech worker and audio cues
    state_machine.py       states, hotkey, transitions, events
    crash.py               process/thread/Tk crash reporting
    logger.py              JSONL command log
    settings.py            settings.json persistence
    secrets.py             Windows Credential Manager wrapper
    result_handler.py      result → speech + HUD mapping
    llm/                   provider, validation, processor
    tools/                 all 13 tools, registry, risk, executor, confirm
  ui/
    hud.py                 always-on-top HUD
    ring.py                state animations
    setup_wizard.py        first-run wizard and settings window
  tests/                   286 unit tests + wizard/smoke helpers
```

---

## Known limitations

- **Windows only.** The tools use Windows APIs (pycaw, pywinauto, winsound,
  pyttsx3 voices).
- **Blocking calls cannot be interrupted.** A capture or Gemini request already
  in flight finishes in the background; its result is discarded, and no action
  runs after the hotkey press.
- **Timers are in memory** and disappear on exit.
- **NIM provider is a stub.** Only Gemini works today.
- **Internet is required** for speech recognition and for Gemini commands.
  Offline mode would need local speech-to-text and a local model.
- **Free-tier limits apply** to both Google Speech Recognition and Gemini.
- The HUD is designed for one user on the interactive desktop; it is not a
  service and does not run at the login screen.
