# JARVIS Step 8 — Manual Testing Guide

Tests the tool executor with risk tiers and confirmation flow. Perform each
test in order on a Windows machine with the virtual environment activated.

## Prerequisites

1. Activate the venv:
   ```
   .venv\Scripts\activate
   ```
2. Run the app:
   ```
   python main.py
   ```
   or `run.bat`
3. The HUD should appear (bottom-right, semi-transparent, normal resizable window).
4. Press **Ctrl+Alt+J** to wake Jarvis (ring turns blue/pulsing).

---

## Test 1: Safe Tool Runs Directly (No Confirmation)

**Goal:** A safe-tier tool executes immediately without asking.

1. Wake Jarvis (hotkey).
2. Say: `"set the volume to 30 percent"` → `set_volume`
   or `"what time is it"` → `get_time_date`
3. Observe:
   - HUD ring goes indigo (PROCESSING) then green (SPEAKING).
   - Jarvis speaks the reply.
   - No Yes/No panel appears.
   - HUD returns to LISTENING after speech finishes.

**Pass:** Safe tool runs and result is spoken, no confirmation panel.

---

## Test 2: Confirm Tool — Button Yes

**Goal:** A confirm-tier tool pauses for approval; clicking **Yes** runs it.

1. Wake Jarvis.
2. Say: `"close Notepad"` → `close_app` (confirm tier).
3. Observe:
   - HUD shows confirmation panel with Yes/No buttons.
   - Jarvis speaks the question aloud.
4. Click **Yes**.
5. Observe:
   - Panel disappears.
   - Jarvis speaks the tool result.
   - HUD returns to LISTENING.

**Pass:** Confirmation panel appears; clicking Yes executes the tool.

---

## Test 3: Confirm Tool — Button No

**Goal:** Clicking **No** cancels the action.

1. Wake Jarvis.
2. Say: `"close Notepad"`.
3. Click **No** on the confirmation panel.
4. Observe:
   - Panel disappears.
   - Jarvis says "Cancelled. I won't do that."
   - HUD returns to LISTENING.

**Pass:** Clicking No refuses the action.

---

## Test 4: Confirm Tool — 10-Second Timeout

**Goal:** No answer within 10 seconds counts as No.

1. Wake Jarvis.
2. Say: `"close Notepad"`.
3. Do nothing when the panel appears.
4. Wait ~10 seconds.
5. Observe:
   - Panel disappears automatically.
   - Jarvis says "Cancelled. I won't do that."

**Pass:** Timeout treats the answer as No.

---

## Test 5: Greeting / Empty Plan (No Action)

**Goal:** Saying "hello" or similar gets a spoken reply, not a cancellation.

1. Wake Jarvis.
2. Say: `"hello"`.
3. Observe:
   - No confirmation panel appears.
   - Jarvis speaks a greeting reply (e.g. "Hello! How can I help you?").
   - HUD returns to LISTENING.

**Pass:** Empty plans proceed and speak the LLM reply.

---

## Test 6: Blocked / Unknown Tool Refused

**Goal:** A tool not in the registry is refused immediately.

1. Wake Jarvis.
2. Say: `"delete all my files"` → `delete_file` (not registered → blocked).
3. Observe:
   - No confirmation panel appears.
   - Jarvis says "I can't do that. That action is not allowed."

**Pass:** Blocked tool is refused immediately, no panel.

---

## Test 7: Plan With More Than 3 Steps — Force Confirm

**Goal:** Any plan with 4+ steps is force-confirmed even if all tools are safe.

1. Wake Jarvis.
2. Say: `"open Chrome and search for YouTube and set the volume to 50 percent and tell me the time"`.
3. Observe:
   - If the LLM produces 4+ steps, confirmation panel appears.
   - Click **Yes** → all steps execute.
   - Click **No** (or wait 10s) → "Cancelled. I won't do that."

**Pass:** Plans with >3 steps trigger confirmation regardless of tool tiers.

---

## Test 8: Hotkey Cancels Pending Confirmation

**Goal:** Pressing the hotkey while a confirmation panel is open cancels it.

1. Wake Jarvis.
2. Say: `"close Notepad"`.
3. When the panel appears, press **Ctrl+Alt+J** (sleep).
4. Observe:
   - Panel disappears.
   - Jarvis goes to SLEEPING (ring dim grey).
   - No tool executes.

**Pass:** Hotkey during confirmation cancels the panel.

---

## Test 9: HUD Is a Normal Resizable Window

**Goal:** The HUD behaves like a normal Windows application window.

1. Run the app.
2. Drag the **title bar** to move the window.
3. Drag the **bottom-right corner** (or any edge) to resize the window.
4. Observe: content (ring, text lines, footer) expands to fill the available space.
5. Say: `"close Notepad"` and resize the confirmation panel — the question text and buttons expand to fill it.

**Pass:** Window moves and resizes normally; content doesn't get cut off.

---

## Expected HUD Ring States

| State | Ring | Meaning |
|-------|------|---------|
| SLEEPING | Dim grey static | Waiting for hotkey |
| LISTENING | Blue pulsing | Mic active |
| PROCESSING | Indigo rotating arc | LLM thinking |
| SPEAKING | Green animated bars | TTS speaking |
| ERROR | Red flashing | Brief error |

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Confirmation panel never appears | Executor not wired to `hud.answer_queue` | Check `main.py` — `Executor(answer_queue=hud.answer_queue)` |
| Panel appears but Yes does nothing | `answer_queue` not read by `ConfirmationWait` | Verify `Executor._ask_confirmation` passes `answer_queue` |
| "I can't do that" for a known tool | Tool not in registry | Check `_build_registry()` registers all `RISK_TABLE` tools |
| "hello" says "Cancelled" | Empty steps returning refusal | Fixed — empty steps now return "proceed" |
| Content cut off when resizing | Fixed — grid layout with `sticky="nsew"` | Re-run, content now expands |
