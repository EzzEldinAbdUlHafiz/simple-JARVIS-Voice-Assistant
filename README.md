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
4. Hotkey test (default: Ctrl+Alt+J)
5. Voice test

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
- Voice notes: saved to a notes folder as timestamped text files

## Troubleshooting
See the README section on PyAudio installation, hotkey conflicts, and rate limits.
