# simple JARVIS Voice Assistant

A simple JARVIS-inspired personal voice assistant for Windows, written in Python
for an HCI course project. Phase 1 is voice only.

## Prerequisites
- Windows 10 or 11
- Python 3.11 or newer
- A working microphone
- Internet connection (for Google Speech Recognition and Gemini)

## Setup
1. Clone / extract this project.
2. Create and activate a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   ```
3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
4. Run the app:
   ```
   python main.py
   ```
   Or use `run.bat` to activate the environment and start the app.

## First run
On first launch the setup wizard guides you through:
1. API key (paste your Gemini key; saved via Windows Credential Manager / keyring)
2. Microphone check
3. Noise calibration
4. Hotkey test (default: Ctrl+Alt+J; alternatives offered if the key is taken)
5. Voice test

Each step shows pass or fail. You can skip the wizard, but Jarvis will run with
limited functionality until the key and calibration are done (the gear icon can
finish setup later). The wizard only appears while the key or the calibration
file is missing.

## Session mode
For test sessions, start with:

```
run.bat --session
```

(or `.venv\Scripts\python main.py --session`). This skips the wizard and runs a
quick self-check instead: API key works, microphone works, hotkey registered.
Each check is reported as PASS or FAIL with the reason; the app continues to the
HUD either way.

## Settings
Click the ⚙ gear on the HUD to open settings:
- **API key** — test and save a new key, or remove the saved one
- **Microphone** — recalibrate the noise threshold (Jarvis must be asleep)
- **Hotkey** — pick and test a new global wake/sleep hotkey (applied immediately)
- **Provider** — Gemini (active); NVIDIA NIM is listed but not configured yet

Settings (hotkey, provider) are stored in `%APPDATA%\Jarvis\settings.json`.
The API key stays in Windows Credential Manager; calibration is in
`%APPDATA%\Jarvis\calibration.json`.

## Hotkey
Press **Ctrl+Alt+J** to wake Jarvis (SLEEPING → LISTENING). Press again to sleep.
The hotkey is configurable in settings. If the key is already owned by another
application, Jarvis automatically falls back to the next free alternative, uses
it for this and later launches, and says which key it chose.

The hotkey is also the universal stop: it cancels queued and in-flight speech,
hides a pending confirmation, and drops any plan that has not executed yet.

## Errors and stopping
- Every failure is both spoken and shown on the HUD: the reason appears on
  line 2 (red for errors) while what was heard stays on line 1.
- Microphone, speech-service, network, API key, rate-limit and brightness
  failures each have their own clear message. Raw exceptions stay in the log.
- If the microphone, voice output or LLM provider cannot start, Jarvis still
  opens in a reduced mode and tells you what is wrong instead of crashing.
- Timers keep running while the HUD is open but do not survive a restart.
- Closing the HUD cancels speech and pending work first, then exits cleanly.

## Supported voice commands
- "open Chrome and search for YouTube"
- "set the volume to 30 percent"
- "set a five minute timer"
- "close Notepad" (requires confirmation)
- "what time is it" / "what is the date"
- "record a voice note"
- "play / pause / next / previous" (media control)

## Logs and notes
- Command log: `%APPDATA%\Jarvis\commands.jsonl` (one JSON line per cycle)
- Settings: `%APPDATA%\Jarvis\settings.json`
- Calibration: `%APPDATA%\Jarvis\calibration.json`
- Audio cues: `%APPDATA%\Jarvis\cues\` (`wake.wav`, `sleep.wav`, `error.wav`)
- Voice notes: timestamped **MP3 audio files** in the project `voice notes/`
  folder (recording ends when you pause; no transcription involved)

## Troubleshooting
| Symptom | Likely cause | Fix |
|---|---|---|
| `I can't access the microphone.` | Input device disabled, unplugged, or in use | Re-enable it in Windows Sound settings; close the other app; replug the mic. |
| `I can't reach the speech service.` | No internet or Google is unreachable | Reconnect and retry. |
| `I need an API key before I can answer.` | No saved key | Enter a key in the setup wizard or the gear → API key tab. |
| `My API key is not valid.` | Key revoked or pasted incorrectly | Re-enter and test the key in settings. |
| `I've reached my request limit.` | Free-tier quota exhausted | Wait for the quota reset or use another key. |
| Hotkey does nothing | The configured key is owned by another app | Jarvis falls back automatically; otherwise pick another key in settings. |
| No speech, HUD still updates | TTS engine failed to start | HUD shows `Voice output is unavailable.` Fix the Windows voice and restart. |
| `The key works but could not be saved` | Credential Manager access problem | Retry; check Windows Credential Manager permissions. |

See `STEP12_MANUAL_TESTING.md` for the full forced-failure matrix.
