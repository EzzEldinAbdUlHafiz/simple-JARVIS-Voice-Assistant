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
The hotkey is configurable in settings.

## Supported voice commands
- "open Chrome and search for YouTube"
- "set the volume to 30 percent"
- "set a five minute timer"
- "close Notepad" (requires confirmation)
- "what time is it" / "what is the date"
- "record a voice note"
- "play / pause / next / previous" (media control)

## Logs and notes
- Command log: JSON lines file (location configured in config/logger)
- Voice notes: recorded from the microphone and saved as timestamped **MP3 audio files** in the project `voice notes/` folder (recording ends when you pause; no transcription involved)

## Troubleshooting
See the README section on PyAudio installation, hotkey conflicts, and rate limits.
