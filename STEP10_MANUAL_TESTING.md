# Step 10 Manual Testing Guide

**Prerequisites**
- The virtual environment is activated and `run.bat` (or `main.py`) launches the HUD.
- A Gemini API key is saved in Windows Credential Manager (from the Step 11 wizard or set manually via `core/secrets.py`).
- Hotkey: `Ctrl + Alt + J` (toggles SLEEPING ↔ LISTENING).
- Built-in microphone and speakers are working.

**How to wake Jarvis**
1. Press `Ctrl + Alt + J`. The HUD ring turns pulsing blue (LISTENING).
2. Speak your command clearly. Jarvis transcribes, interprets via the LLM, and speaks/acts on the result.
3. Press `Ctrl + Alt + J` again to put Jarvis back to sleep (SLEEPING, dim grey ring) when done testing.

---

## Tool 1: get_time_date (safe — runs directly)

**Voice commands**
- "What time is it?"
- "What's the date today?"
- "Tell me the time and date"

**Expected behavior**
- Jarvis speaks something like: *"The time is 3:30 PM on Sunday, December 13, 2026."*
- HUD line 1 shows what you heard; line 2 shows the result.
- No confirmation popup (safe tier).

---

## Tool 2: answer (safe — runs directly)

**Voice commands**
- "What is the capital of France?"
- "Tell me about the planet Mars."
- "How do you make coffee?"

**Expected behavior**
- Jarvis sends the question to Gemini and speaks back a one-or-two-sentence answer.
- Example: *"Paris is the capital and most populous city of France."*
- No confirmation popup (safe tier).
- If no API key is saved, Jarvis says: *"I need an API key before I can answer."*

---

## Tool 3: voice_note (safe — runs directly)

**Voice commands**
- "Take a voice note."
- "Record a note."
- "Make a voice note."

**Expected behavior (interactive)**
1. Jarvis records from the microphone (confirmation popup does NOT appear; this is safe tier).
2. Speak your note content, e.g. *"Remember to buy milk and eggs."*
3. **Pause** when finished — the recording ends on silence (or at the phrase/time limit).
4. Jarvis confirms: *"Saved your voice note."*
5. The note is saved as a timestamped **MP3 audio file** in the project `voice notes/` folder (e.g. `voice_note_20261213_153000.mp3`). You can play it back in any media player — nothing is transcribed and no text file is written.

**Edge cases to try**
- Say nothing / stay silent → Jarvis says: *"I didn't hear anything. Your note was not saved."*
- Microphone unavailable → Jarvis says: *"Error: I couldn't record your note (...)."*

---

## Tool 4: media_control (safe — runs directly)

**Voice commands**
- "Play music."
- "Pause."
- "Next track."
- "Previous track."

**Expected behavior**
- Jarvis presses the corresponding media key and speaks confirmation, e.g. *"Play pressed."*, *"Pause pressed."*, *"Next pressed."*, *"Previous pressed."*
- If media player is open, playback should respond accordingly.
- No confirmation popup (safe tier).

---

## Tool 5: type_text (confirm — asks first)

**Voice commands**
- "Type hello world."
- "Type this is a test into Notepad."
- "Write hello in Word."

**Expected behavior (confirmation flow)**
1. Jarvis asks aloud: *"Are you sure you want to type text?"*
2. The HUD shows a confirmation panel with **Yes** and **No** buttons.
3. Answer **by voice** ("yes" / "no") or **click a button** on the HUD.
4. If you answer **yes** within 10 seconds:
   - Jarvis focuses Notepad (opens it if not running; falls back to Word).
   - Waits ~0.5 s for focus, then types the text.
   - Speaks: *"Typed into notepad."*
5. If you answer **no** or stay silent for 10 seconds:
   - Jarvis says: *"Cancelled. I won't do that."*
   - Nothing is typed.

**Reliability check (required by "Done when")**
Repeat the full "type hello world" → confirm yes → verify text appears flow **three times in a row** into Notepad. Each time:
1. Close Notepad between attempts (or clear it).
2. Wake Jarvis, say "type hello world", answer yes.
3. Confirm the text `hello world` appears in Notepad.
All 3 attempts should succeed.

---

## Full end-to-end voice sequence (recommended)

Run these one at a time, waking Jarvis before each:

| # | Say | Expect |
|---|-----|--------|
| 1 | "What time is it?" | Time + date spoken |
| 2 | "What is 2 plus 2?" | Short answer spoken |
| 3 | "Take a voice note." → speak content → pause | MP3 saved in `voice notes/`, confirmation spoken |
| 4 | "Play music." | Media key pressed, confirmation spoken |
| 5 | "Type hello world." → answer "yes" | "hello world" appears in Notepad |
| 6 | "Type hello again." → answer "no" (or silence) | "Cancelled. I won't do that." |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| HUD doesn't appear / hotkey does nothing | Hotkey conflict or not registered | Try a different hotkey in `config.py`; check another app isn't using `Ctrl+Alt+J` |
| Jarvis doesn't hear you | Mic not calibrated / threshold too high | Re-run the setup wizard or recalibrate the mic |
| "I need an API key" | No Gemini key saved | Set the key via the setup wizard or `core/secrets.py` |
| "I couldn't work that out" | LLM rejected the plan | Rephrase the command; check internet connection |
| Confirmation popup never appears for type_text | `type_text` not registered as confirm | Verify `RISK_TABLE` in `config.py` has `"type_text": "confirm"` |
| Text doesn't appear in Notepad | Focus delay too short / wrong window | Notepad must be the focused target; increase `_TYPE_DELAY_SECONDS` if needed |
| Notes folder not created | Project folder is read-only | The app creates the project `voice notes/` folder automatically; check write permissions |

---

**Command log:** Every cycle is logged to `%APPDATA%\Jarvis\commands.jsonl` if you need to review what was heard, the parsed steps, risk tier, and outcome.