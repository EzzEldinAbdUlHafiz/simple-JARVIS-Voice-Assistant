# Step 12 Manual Testing Guide

This guide forces every failure path added in Step 12 and checks that the app
always says what is wrong, shows it on the HUD, and stays usable. Nothing here
should crash, hang, or fail silently.

**Prerequisites**

- The virtual environment is activated and `run.bat` launches the HUD.
- A working microphone and speakers, and a valid Gemini API key.
- An internet connection for the happy-path rows, and the ability to disconnect
  it for the failure rows.
- Hotkey default: `Ctrl + Alt + J` (the wizard or settings can change it).

**Where things are stored**

| What | Location |
|---|---|
| API key | Windows Credential Manager (service `jarvis`, user `gemini_api_key`) |
| Settings | `%APPDATA%\Jarvis\settings.json` |
| Calibration | `%APPDATA%\Jarvis\calibration.json` |
| Command log | `%APPDATA%\Jarvis\commands.jsonl` |
| Cue files | `%APPDATA%\Jarvis\cues\` (`wake.wav`, `sleep.wav`, `error.wav`) |
| Voice notes | project folder `voice notes\voice_note_*.mp3` |

Each failure row checks three things:

1. **Spoken:** Jarvis says the exact line below.
2. **HUD:** the same reason appears on line 2 (red for errors).
3. **Usable:** Jarvis keeps running; the next command still works.

---

## A. Failure injection

| # | Force | Steps | Expected spoken + HUD |
|---|---|---|---|
| A1 | No microphone at startup | Disable the default input device in Windows Sound settings, then launch `run.bat` | App starts. HUD shows `I can't access the microphone.` The wizard/self-check mic row is FAIL. No crash. Re-enable the device and restart. |
| A2 | Mic unplugged mid-run | Wake Jarvis, unplug the USB mic, speak | One `I can't access the microphone.` (spoken + HUD), then a ~2 s backoff. App stays alive and retries. Replug and verify a command works. |
| A3 | No internet during recognition | Disconnect Wi-Fi/Ethernet, wake, speak a sentence | `I can't reach the speech service. Check your connection.` Returns within the recognition timeout (10 s). Reconnect and retry. |
| A4 | Bad key | Run `python -c "from core.secrets import set_key; set_key('invalid-key')"`, wake, speak a command | `My API key is not valid.` No stale plan runs. Restore the key via settings. |
| A5 | Expired / revoked key | Use a revoked key in settings / Credential Manager, speak a command | `My API key is not valid.` No crash. |
| A6 | Rate limit | Use a key with exhausted quota (or fire many rapid requests), speak a command | `I've reached my request limit. Try again later.` No stale plan runs. |
| A7 | Missing key | Remove the saved key, wake, speak | `I need an API key before I can answer.` The wizard/self-check points at the key. |
| A8 | Tool exception | Console: build an `Executor` with a handler that raises, call `_execute_step` | `Error: <tool> failed. Check the log for details.` The raw exception appears only in the log. |
| A9 | App not found | Say "open blender" on a machine without Blender | `Error: could not find 'blender' on this PC.` App remains usable. |
| A10 | Brightness unsupported | On a display without DDC/CI, say "set brightness to 50 percent" | `I can't control the brightness on this display.` No traceback is spoken. |
| A11 | No audio output endpoint | Disable the output device, say "set volume to 30 percent" | `I can't find an audio output device.` App remains usable. |
| A12 | Log folder missing | Delete `%APPDATA%\Jarvis` (keep the credential), launch, issue a command | The folder is recreated; `commands.jsonl` is written; no silent loss. |
| A13 | TTS unavailable | Temporarily break pyttsx3 (or run the unit tests), launch | HUD shows `Voice output is unavailable.` App still listens and shows text; no SPEAKING hang. |

---

## B. Stop mechanism

The hotkey must always stop **everything**: queued and in-flight speech, a
pending confirmation, and any plan that has not executed yet.

| # | Force | Expected |
|---|---|---|
| B1 | Hotkey during a long spoken reply | Audio stops within ~0.5 s; state becomes SLEEPING; no further speech. |
| B2 | Hotkey with queued speech | The speech queue is cleared; nothing is spoken after the cut. |
| B3 | Hotkey with a confirmation panel open | Panel hides, nothing executes, the pending plan is cleared, the next command works. |
| B4 | HUD **No** button | Panel hides; a refusal is spoken; nothing executes. |
| B5 | HUD **Yes** button | Panel hides; the plan executes; the result is spoken and shown. |
| B6 | Voice "no" / "cancel" | Same as HUD No. |
| B7 | Voice "yes" | Same as HUD Yes. |
| B8 | Confirmation timeout (10 s) | Panel hides; `No answer, so I cancelled it.`; nothing executes. |
| B9 | Hotkey while the LLM is thinking | After the request returns, no tool runs and nothing is spoken; state stays SLEEPING. |
| B10 | Unclear confirmation answer | Jarvis keeps listening; the timeout eventually cancels and speaks the timeout line. |

---

## C. Timers, notes, folders and exit

| # | Check | Expected |
|---|---|---|
| C1 | Set a 10 s timer while LISTENING | Jarvis speaks the alert in SPEAKING and does not transcribe itself, then returns to LISTENING. |
| C2 | Timer while SLEEPING | The alert is spoken; state stays SLEEPING (mic closed). |
| C3 | Voice note | Saves a timestamped `voice_note_*.mp3` in the project `voice notes\` folder; no text file. |
| C4 | Voice note with mic dead | Spoken microphone error; no empty file. |
| C5 | Command log | Appends one JSON line per cycle to `%APPDATA%\Jarvis\commands.jsonl`. |
| C6 | Settings / calibration | Still in `%APPDATA%\Jarvis\settings.json` and `calibration.json`. |
| C7 | Cues | `wake.wav`, `sleep.wav`, `error.wav` exist under `%APPDATA%\Jarvis\cues\`. |
| C8 | Clean exit | Close the HUD during speech and during a confirmation: the process exits within ~5 s, no orphan `python.exe`, and the log ends with `JARVIS shut down cleanly.` |
| C9 | Restart | All folders/files are still present; the wizard is skipped; the hotkey works. |

---

## D. Normal regression

| Check | Expected |
|---|---|
| "open Chrome and search for YouTube" | Chrome opens and the search runs. |
| "set the volume to 30 percent" | Volume is set. |
| "set a five minute timer" | Timer is confirmed and later fires. |
| "close Notepad" | Asks for confirmation; voice and buttons both work. |
| "what time is it" | Time is spoken. |
| "record a voice note" | Saves an MP3. |
| "play / pause / next / previous" | Media keys work. |
| Session mode | Three PASS/FAIL rows still appear. |
| `pytest -q` | All tests pass. |

---

## Expected messages (reference)

| Situation | Spoken + HUD line |
|---|---|
| Microphone unavailable | `I can't access the microphone.` |
| Speech service unreachable | `I can't reach the speech service. Check your connection.` |
| Missing key | `I need an API key before I can answer.` |
| Bad / expired key | `My API key is not valid.` |
| Rate limit | `I've reached my request limit. Try again later.` |
| LLM timeout | `I couldn't reach my brain in time. Try again.` |
| No internet (LLM) | `I'm not connected to the internet.` |
| Invalid LLM response | `I couldn't work that out. Try again.` |
| Tool exception | `Something went wrong while doing that.` |
| Confirmation timeout | `No answer, so I cancelled it.` |
| Brightness unsupported | `I can't control the brightness on this display.` |
| No audio output | `I can't find an audio output device.` |
| Voice output unavailable | `Voice output is unavailable.` |
| Unexpected internal error | `Something went wrong, but I'm still running.` |
| Hotkey fallback | `That hotkey is taken. I'm using <hotkey> instead.` |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| HUD says the mic is unavailable | Device disabled, unplugged, or used by another app | Re-enable it in Windows Sound settings, close the other app, restart Jarvis. |
| Every command says "not connected" | Wi-Fi/Ethernet is down or the proxy is blocking Google | Reconnect and retry. |
| "My API key is not valid." | Key was revoked or pasted incorrectly | Re-enter the key in settings (it is tested before saving). |
| "I've reached my request limit." | Free-tier quota exhausted | Wait for the quota reset or use another key. |
| The hotkey does nothing at startup | The configured key is owned by another app | Jarvis automatically falls back to the next free key and says which one; check the footer or `settings.json`. |
| No speech, but the HUD updates | TTS engine failed to start | HUD shows `Voice output is unavailable.` Fix the Windows voice, then restart. |
| Close is slow | A blocking capture or request is finishing | Wait up to ~5 s; shutdown cancels speech and pending work first. |
