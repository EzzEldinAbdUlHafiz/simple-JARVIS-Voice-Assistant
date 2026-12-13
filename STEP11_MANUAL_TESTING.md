# Step 11 Manual Testing Guide

**Prerequisites**
- The virtual environment is activated and `run.bat` launches the HUD.
- Built-in microphone and speakers are working.
- Hotkey default: `Ctrl + Alt + J` (the wizard or settings can change it).
- Internet connection for the Gemini key test.

**Where things are stored**
- API key: Windows Credential Manager (service `jarvis`, user `gemini_api_key`)
- Settings (hotkey, provider): `%APPDATA%\Jarvis\settings.json`
- Calibration: `%APPDATA%\Jarvis\calibration.json`
- Command log: `%APPDATA%\Jarvis\commands.jsonl`

---

## A. First run (wizard)

**Setup:** delete the saved key and rename the calibration file so the app
counts as a fresh machine:

```
python -c "from core.secrets import delete_key; delete_key()"
ren %APPDATA%\Jarvis\calibration.json calibration.json.bak
```

Then launch `run.bat`. The five-step wizard appears on top of the HUD.

| Step | Action | Expected |
|------|--------|----------|
| 1 API key | Paste a valid key → **Test & Save** | Green: “API key works and was saved.” |
| 1 API key | Leave empty → **Test & Save** | Red: “No API key was entered.” |
| 2 Microphone | **Start listening**, say a sentence | Green “Microphone works.” + transcript shown |
| 3 Noise calibration | **Start calibration**, stay quiet | Green: “Calibrated. Energy threshold: N.” and `calibration.json` recreated |
| 4 Hotkey | **Start test**, press `Ctrl + Alt + J` | Green: “ctrl+alt+j works.” |
| 5 Voice | **Speak test line** → **Yes** | Green: “Voice test passed.” |
| Summary | **Finish** | Wizard closes; HUD registers the hotkey; loop starts |

**Verify the skip detection:** close the app, launch again — the wizard must
NOT appear.

---

## B. Forced failures

| Force | Expected |
|-------|----------|
| Paste `invalid-key` → Test & Save | Red: “My API key is not valid.”; key NOT saved |
| Disconnect internet → Test & Save | Red timeout/connection message (never “invalid key”) |
| Stay silent during the mic check | Red: “I didn’t hear anything…” |
| Mumble during the mic check | Red: “I heard something but couldn’t understand it…” |
| Never press the hotkey | After 10 s: “No key press detected…”, alternatives list appears |
| Pick an alternative hotkey → Start test | Test passes with the chosen key |
| Mute speakers, speak test, press No | Tips shown; Speak test can be retried |
| Close the wizard before key + calibration pass | Confirmation: “Setup is incomplete… Continue anyway?” |
| Continue anyway | HUD starts; summary noted limited functionality |

---

## C. Settings gear

Open the gear while Jarvis is awake:

1. Jarvis goes to SLEEPING automatically; the Settings window appears topmost.
2. **API key tab:** change the key → Test & Save → green; **Remove saved key** → “Saved key removed.”
3. **Microphone tab:** Recalibrate → threshold updates.
4. **Hotkey tab:** pick `ctrl+shift+j` → Test & Save → footer label updates;
   the old hotkey does nothing, the new one wakes/sleeps Jarvis. Close the app,
   relaunch — the new hotkey persists (check `settings.json`).
5. **Hotkey failure rollback:** pick a hotkey another app owns (if you have one)
   → red message; the previous hotkey still works.
6. **Provider tab:** NIM is disabled (“not configured yet”); Gemini saves.

---

## D. Session mode

1. Run: `run.bat --session` (or `.venv\Scripts\python main.py --session`).
2. The wizard must NOT appear.
3. A topmost “Session self-check” dialog lists:
   - `PASS key: API key works.`
   - `PASS mic: Heard: "…"` (say something)
   - `PASS hotkey: registered.`
4. Force a failure (delete the key first) → the key row shows FAIL with the
   reason; mic and hotkey rows still evaluated; after OK the HUD continues to run.
5. Wake Jarvis with the hotkey and run one command (“what time is it”) to confirm
   the pipeline works after session mode.

---

## E. Regression sanity

| Check | Expected |
|-------|----------|
| “What time is it?” | Time spoken, no confirmation popup |
| “Open Chrome and search for YouTube” | Chrome opens, search runs |
| “Set the volume to 30 percent” | Volume set |
| “Close Notepad” | Confirmation question; voice/button answers work; 10 s timeout = no |
| “Type hello world” | Confirmation; text typed into Notepad |
| Hotkey during SPEAKING | Speech cancels, Jarvis sleeps |
| Close HUD window | Clean exit, no lingering threads |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Wizard appears every launch | Key not saved or calibration.json missing | Complete steps 1 and 3, or finish later via the gear |
| “The key works but could not be saved” | Keyring/Credential Manager issue | Retry; check Windows Credential Manager access |
| Hotkey test never detects the press | Another app owns that hotkey | Choose an alternative in the list |
| New hotkey not saved after restart | Settings write failure | Check `%APPDATA%\Jarvis` permissions |
| Recalibrate refuses | Jarvis is awake | Put Jarvis to sleep (hotkey) and retry |
| Session mode shows FAIL hotkey | Hotkey conflict at registration | Read the detail; change the hotkey in settings |
