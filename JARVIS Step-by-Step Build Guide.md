# JARVIS Voice Assistant: Step-by-Step Build Guide for the Agent

*The master development plan is approved. This guide turns it into ordered build steps. Follow the steps in order. Do not start a step until the previous step's "Done when" check passes. Do not build any evaluation or testing tooling beyond the command log. Do not add features that are not in this guide.*

## Ground Rules

- Target: Windows 10 or 11, Python 3.11 or newer, one virtual environment.
- English only. Voice input only in this phase, but input must sit behind an interface so a camera can plug in later.
- Never hard-code or log the API key. Store it with keyring in Windows Credential Manager.
- The LLM never decides risk. A fixed risk table in code decides.
- Every command cycle is logged to a JSON lines file: timestamp, recognized text, raw model output, parsed steps, risk tier, outcome, latency in milliseconds.
- Keep each module small and testable. Add a short docstring to every public function.
- tkinter and customtkinter must run on the main thread. The listening loop runs in a background thread and talks to the HUD through a thread-safe queue.

## Target Project Structure

- main.py
- requirements.txt
- README.md
- config.py (hotkey, thresholds, timeouts, risk table, word lists)
- core/state\_machine.py
- core/listener.py
- core/recognizer.py
- core/feedback.py
- core/logger.py
- core/secrets.py (keyring wrapper)
- core/llm/base.py, core/llm/gemini.py, core/llm/nim.py
- core/tools/registry.py, core/tools/risk.py, plus one module per tool group
- ui/hud.py, ui/setup\_wizard.py
- tests/ (small unit tests for pure logic)

## Step 1: Environment and Skeleton

**Do:**

1. Create the folder structure above with empty modules and docstrings.
2. Create requirements.txt with: SpeechRecognition, PyAudio, pyttsx3, keyboard (or pynput) for the global hotkey, customtkinter, keyring, pyautogui, pywinauto, pycaw, comtypes, screen-brightness-control, google-generativeai (or the current Gemini SDK), requests, pytest.
3. Install everything in a fresh virtual environment.
4. Write a tiny script that lists microphones and records two seconds of audio.

**Done when:** all packages import without errors, and the script records audio from the built-in microphone. If PyAudio fails to install, find a working wheel or an alternative backend before continuing.

## Step 2: Config and Logger

**Do:**

1. In config.py define: default hotkey (Ctrl+Alt+J), pause\_threshold 0.8 s, phrase\_time\_limit 10 s, listen timeout 5 s, LLM timeout 8 s, confirmation timeout 10 s, "I didn't catch that" cooldown of 4 s, and the yes and no word lists.
2. Define the risk table in config or core/tools/risk.py as a dictionary from tool name to tier: safe, confirm or blocked.
3. Build core/logger.py that appends one JSON object per command cycle to a log file and never crashes the app if writing fails.

**Done when:** a unit test writes and reads back a log entry, and the risk table returns the correct tier for every planned tool name.

## Step 3: State Machine and Hotkey

**Do:**

1. Implement states: SLEEPING, LISTENING, PROCESSING, SPEAKING. Add an ERROR flash that returns to the previous state.
2. Register the global hotkey. Pressing it toggles SLEEPING and LISTENING from any state. If registration fails, raise a clear error the setup wizard can catch.
3. Add a thread-safe event queue that publishes every state change and message for the HUD.

**Done when:** a console run shows state changes printed when the hotkey is pressed, including toggling while in PROCESSING and SPEAKING.

## Step 4: Speech Recognition

**Do:**

1. Define an input interface with a get\_command method, and a Recognizer interface with a transcribe method.
2. Implement the microphone source and the Google recognizer using SpeechRecognition.
3. Map outcomes to three results: silence (nothing heard, stay quiet), unintelligible (UnknownValueError), and service failure (RequestError). Return a typed result object, not raw exceptions.
4. Run the loop in a background thread: while LISTENING, capture a phrase, transcribe it, and publish the result. Do not listen while SPEAKING.
5. Add the one-time noise calibration function (adjust\_for\_ambient\_noise for 1 to 2 seconds) and persist the resulting threshold.

**Done when:** in the console, speaking a sentence prints the transcript, silence prints nothing, mumbling reports unintelligible, and disconnecting the internet reports a service failure.

## Step 5: Feedback (Speech and Audio Cues)

**Do:**

1. Implement text to speech with pyttsx3 on its own worker thread with a queue, so speaking never blocks the loop.
2. Add short audio cues for wake, sleep and error (generated tones or small bundled sound files).
3. Wire the state machine: while speaking, the state is SPEAKING and the mic is ignored. When speech finishes, return to LISTENING.
4. Spoken messages: unintelligible says "I didn't catch that." (apply the 4 second cooldown to the spoken version only, the HUD text always shows). Service failure says a distinct connection message.

**Done when:** Jarvis speaks replies, the chime plays on wake and sleep, and it never transcribes its own voice.

## Step 6: HUD

**Do:**

1. Build a small always-on-top, semi-transparent customtkinter window.
2. Add the state ring: sleeping dim grey, listening pulsing blue, thinking spinning, speaking animated waveform, error brief red flash.
3. Add two text lines: what Jarvis heard, then what it is doing or the result.
4. Add a confirmation panel with a question and Yes and No buttons, hidden unless needed.
5. Add a hotkey label and a settings gear (opens the wizard in Step 11).
6. Poll the event queue every 50 ms with the after method. Never touch the UI from the background thread.

**Done when:** running main.py shows the HUD, and pressing the hotkey changes the ring and text in real time without freezing the window.

## Step 7: LLM Layer

**Do:**

1. Define the base interface: interpret(text) returns a Plan object with a speech string and a list of steps (tool name and arguments).
2. Implement the Gemini provider with temperature 0, an 8 second timeout and one retry. Instruct the model with a system prompt that lists every tool, its arguments, and demands JSON only.
3. Validate the JSON strictly against the tool registry. Reject unknown tools, wrong argument types and malformed JSON. A rejection counts as a failed command and Jarvis says it could not work that out. Never guess.
4. Implement core/secrets.py with keyring get, set and delete for the API key.
5. Implement a stub NIM provider class with the same interface, using the OpenAI-compatible endpoint, so the provider can be swapped by config.
6. Log the raw model output and latency for every call.
7. Handle the distinct failures: missing key, bad key, rate limit (429), timeout, and no network. Each gets its own short spoken message.

**Done when:** a console test sends "open chrome and search for youtube" and receives a valid, validated plan. Garbage output from a mocked provider is rejected cleanly.

## Step 8: Tool Registry and Risk Flow

**Do:**

1. Build core/tools/registry.py: each tool is registered with a name, typed argument schema, description and handler.
2. Build the executor: for each step in a plan, look up the tier in the fixed risk table. Safe runs directly. Confirm asks the user first. Blocked is refused with a spoken explanation. Unknown tools are refused.
3. Treat any plan with more than three steps as confirm, regardless of its tools.
4. Build the confirmation flow: Jarvis asks aloud and the HUD shows the buttons. The first answer wins, from voice or button. After 10 seconds with no answer, treat it as no and say so.
5. Match spoken answers on direction using the yes and no word lists. If unclear, ask once more ("Sorry, yes or no?"). If still unclear or silent, treat it as no.

**Done when:** a fake destructive tool name is blocked, a confirm tool waits for an answer and respects voice, button and timeout, and safe tools run immediately. Unit tests cover the yes and no matcher.

## Step 9: Priority Tools

Implement and test each one separately, registering it in the registry and risk table.

**Do:**

1. open\_app and close\_app (close is confirm tier): map friendly names (chrome, word, notepad, calculator, spotify) to executables or protocol launches. Close politely through pywinauto where possible.
2. set\_volume and adjust\_volume using pycaw, accepting a percentage from 0 to 100 and clamping values.
3. set\_brightness using screen-brightness-control, clamped from 0 to 100, with a graceful message if the display does not support it.
4. web\_search: open the default browser with a search URL built from the query, URL-encoded.
5. set\_timer and set\_reminder: background timers that speak and show an alert on the HUD when done. Support several at once and cancelling. Timer state must survive the HUD staying open, but does not need to survive a restart.

**Done when:** each of the voice commands works end to end: "open Chrome and search for YouTube", "set the volume to 30 percent", "set a five minute timer", "close Notepad" (with confirmation).

## Step 10: Remaining Tools

**Do:**

1. get\_time\_date and answer: time and date come from the system clock. Simple questions go to the LLM and are spoken back in one or two sentences.
2. voice\_note: record until a pause or the word "stop", transcribe, and save to a notes folder as a timestamped text file. Confirm by speech.
3. media\_control: play, pause, next and previous using media key presses.
4. type\_text (confirm tier): focus the target window and type the given text with pyautogui, with a short delay before typing and a check that the intended window has focus. Prefer Notepad as the target; allow Word as best effort.

**Done when:** each command works by voice, and typing into Notepad works reliably three times in a row.

## Step 11: Setup Wizard, Settings and Session Mode

**Do:**

1. Build the first-run wizard in the HUD with five steps, each showing pass or fail:
   - API key: paste the Gemini key, send a tiny test request, save with keyring on success.
   - Microphone check: the user says a sentence and sees the recognized text.
   - Noise calibration: one to two seconds of silence, store the threshold.
   - Hotkey test: press the hotkey. If registration fails, offer alternatives.
   - Voice test: Jarvis speaks one line and the user confirms.
2. Detect first run by the absence of a saved key and calibration file.
3. The settings gear lets the user change the key, recalibrate, change the hotkey, and choose the LLM provider.
4. Add a session mode flag (command line argument or config) that skips the wizard and runs a quick self-check instead: key works, mic works, hotkey registered. On failure it shows exactly which check failed.

**Done when:** a fresh machine state runs the wizard once, later launches go straight to the HUD, session mode starts without showing the wizard, and each wizard step reports a failure clearly when forced to fail.

## Step 12: Hardening and Error Handling Pass

**Do:**

1. Review every failure path: no mic, mic unplugged mid-run, no internet, bad or expired key, rate limit, tool exception, app not found, display without brightness support. Each must produce a clear spoken and on-screen message and return to a usable state. The app must never crash or hang silently.
2. Make sure the hotkey always works to stop everything immediately, including cancelling speech and any pending confirmation.
3. Make sure timers, notes and logs are written to sensible folders and that the app exits cleanly.

**Done when:** each failure above has been forced at least once and handled gracefully.

## Step 13: Packaging and Documentation

**Do:**

1. Finalize requirements.txt with pinned versions that were tested.
2. Write README.md with: prerequisites, setup commands, how to get a Gemini key, first-run steps, the hotkey, the list of supported voice commands with example phrases, session mode, where logs and notes are saved, and troubleshooting for PyAudio, hotkey conflicts and rate limits.
3. Add a short run script (for example run.bat) that activates the environment and starts the app.
4. Do a clean install test from scratch following only the README.

**Done when:** someone following only the README gets a working Jarvis on a clean Windows user account.

## Out of Scope for the Agent

- The usability study, tasks, questionnaire, consent form and report. These are handled separately.
- Webcam or gesture input. Only keep the input interface ready for it.
- MCP servers.

## If Time Runs Short

Trim in this order: media\_control, voice\_note, then get\_time\_date and answer. The priority functions (open and close apps, volume and brightness, web search, timers and reminders) and the whole safety, feedback and calibration flow must not be cut.
