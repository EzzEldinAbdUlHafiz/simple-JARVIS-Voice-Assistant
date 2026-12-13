# Step 13 — Clean-install verification

**Date:** 2026-12-13  
**Machine:** Windows 10/11, current desktop user, PowerShell  
**Python:** 3.12.10 (64-bit)  
**Project:** `C:\Users\ezzel\OneDrive\Desktop\jarvis`  
**Purpose:** prove that the pinned `requirements.txt` installs into an empty
virtual environment and that the application imports and its full test suite
passes there.

---

## 1. Procedure

A brand-new virtual environment was created outside the project, using the same
Python version the README recommends:

```powershell
$clean = "C:\Users\ezzel\AppData\Local\Temp\opencode\jarvis-clean-venv"
py -3.12 -m venv $clean
& "$clean\Scripts\python.exe" -m pip install --upgrade pip

& "$clean\Scripts\python.exe" -m pip install -r requirements.txt `
    --index-url https://pypi.org/simple --timeout 20 --retries 2

& "$clean\Scripts\python.exe" -m pip check
& "$clean\Scripts\python.exe" -c "import main; import speech_recognition, pyaudio, pyttsx3, keyboard, customtkinter, keyring, google.generativeai; print('imports ok')"
& "$clean\Scripts\python.exe" -m pytest -q
& "$clean\Scripts\python.exe" tests\wizard_smoke.py
```

The environment was created with the interpreter from the README's
`py -3.12 -m venv .venv` command, not by copying the existing `.venv`.

---

## 2. Results

| Check | Result |
|---|---|
| Fresh venv created with Python 3.12.10 | **PASS** |
| `pip install -r requirements.txt` from PyPI | **PASS** — all 15 top-level packages and their dependencies installed |
| `pip check` | **PASS** — `No broken requirements found.` |
| Import `main` and the core libraries | **PASS** — `imports ok` |
| `pytest -q` | **PASS** — **284 passed**, 3 warnings, 30.73 s |
| `tests\wizard_smoke.py` | **PASS** — 6 wizard pages, settings tabs, `Wizard smoke test passed.` |

The three warnings are the same expected ones as in the development venv:

- `aifc` and `audioop` deprecation notices from `SpeechRecognition`;
- the `google.generativeai` end-of-support notice.

---

## 3. Installed top-level versions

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

Transitive packages resolved by pip matched the development environment except
for three newer patch releases:

| Package | Development venv | Clean venv |
|---|---|---|
| `google-auth` | 2.63.4 | 2.63.5 |
| `google-api-python-client` | 2.204.0 | 2.204.1 |
| `idna` | 3.21 | 3.22 |

All 284 tests passed with those versions, so they are compatible. If exact
transitive reproduction is ever needed, generate a full lockfile with
`pip freeze` and install that instead.

---

## 4. Environment note

The test machine's global pip configuration adds an extra index,
`https://pypi.ngc.nvidia.com`, which was unreachable during the test (DNS lookup
failed). Pip retried it before every package, which made the first attempt very
slow. The clean install above was run with
`--index-url https://pypi.org/simple` and reduced retries to avoid that delay.
This is a property of the test machine, not of the project; a normal user
following the README does not need the flag.

---

## 5. Manual checks for a genuinely clean Windows account

The agent cannot sign in to a separate Windows user account or use a live
microphone and Gemini key. The following checklist is the interactive remainder
of the guide's "Done when" condition:

- [ ] Create a fresh Windows user account with no project settings, no
      `%APPDATA%\Jarvis` folder and no stored `jarvis` credential.
- [ ] Install 64-bit Python 3.12 from python.org and tick "Add python.exe to
      PATH".
- [ ] Follow `README.md` from **Setup from scratch** through `run.bat` without
      consulting any other file.
- [ ] Complete the five-step wizard with a real microphone and a real Gemini key.
- [ ] Verify the hotkey wakes and sleeps Jarvis.
- [ ] Run one command from each tool: open app, close app (confirm), volume,
      adjust volume, brightness, web search, timer, reminder, time/date, answer,
      voice note, media control, type text (confirm).
- [ ] Run one multi-step command, e.g. "open Chrome and search for YouTube".
- [ ] Press the hotkey while Jarvis is speaking and while a confirmation is
      open; verify both stop and nothing executes.
- [ ] Close the HUD, reopen the app, and confirm settings, calibration and the
      API key persist while timers do not.
- [ ] Confirm the files listed in the README exist at the documented paths.

Record the account name, date and any deviations here if this is performed later.

---

## 6. Cleanup

The temporary environment can be deleted at any time:

```powershell
Remove-Item -Recurse -Force "C:\Users\ezzel\AppData\Local\Temp\opencode\jarvis-clean-venv"
```
