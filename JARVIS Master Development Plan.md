# JARVIS Voice Assistant: Master Development Plan

*Status: awaiting explicit approval from Ezz Eldin. Do not start implementation until approved. Evaluation tasks and questionnaire are parked and will be finalized later.*

## 1. Purpose and Scope

A JARVIS-inspired personal voice assistant for Windows, written in Python, for an HCI course project. Phase 1 is voice only. Webcam gestures are a later extension, so input handling must stay modular.

Assignment requirements the build must satisfy: real-time interaction through the microphone, at least three distinct interaction functions, visual or audio feedback, calibration, error handling, and a clear pause or stop mechanism.

## 2. Fixed Decisions

- **Language:** English only.
- **Platform:** Windows. Develop and test on Windows from the start.
- **Programming language:** Python.
- **Pipeline:** voice to text, then LLM, then action, then spoken and on-screen feedback.
- **Wake and sleep:** a global hotkey wakes Jarvis. After that the user speaks commands freely with no wake word. Pressing the same hotkey again puts Jarvis to sleep. This is the pause and stop mechanism. The hotkey must be configurable, because Super+C is likely taken by Windows. Ctrl+Alt+J is a safer default.
- **Speech recognition:** the SpeechRecognition library with Google's free web service, behind a swappable Recognizer interface.
- **Text to speech:** pyttsx3 with the offline Windows voice.
- **LLM:** Gemini free tier first. NVIDIA NIM is the swappable backup. Each user enters their own API key. The key is stored in Windows Credential Manager through the keyring library, never in code or a plain text file.
- **HUD toolkit:** customtkinter.
- **Toolbox:** Python automation libraries first (PyAutoGUI, pywinauto, pycaw, screen-brightness-control). MCP servers are a stretch option only.
- **Environment:** no background noise is expected during use or testing.

## 3. Architecture

### 3.1 Listening loop

A state machine: SLEEPING, LISTENING, PROCESSING, SPEAKING, then back to LISTENING. The hotkey toggles between SLEEPING and LISTENING from any state.

- SLEEPING: the mic is closed and only the hotkey is monitored.
- LISTENING: capture one phrase at a time, ending on silence, with a maximum phrase length so it never hangs.
- PROCESSING: recognition, then the LLM, then the action.
- SPEAKING: the mic is muted or ignored so Jarvis does not hear itself.

The loop runs in a background thread and posts state changes to the HUD through a queue. The mic sits behind a small input interface (get\_command) so a webcam gesture source can plug in later without touching the rest. Every cycle is logged with timestamp, recognized text, interpretation, outcome and latency.

### 3.2 Speech recognition

- Wrap recognize\_google in a Recognizer interface with a transcribe(audio) method returning text.
- Capture settings: pause\_threshold about 0.8 s, phrase\_time\_limit about 10 s, timeout about 5 s so the loop checks the hotkey regularly.
- Calibration runs once on first run, with a manual recalibrate option in settings. No per-wake calibration.
- Error mapping:
  - Silence (nothing heard): stay quiet and keep listening.
  - Speech detected but not understood: Jarvis says "I didn't catch that." Add a short cooldown so it does not repeat every few seconds. The HUD message always shows.
  - Service or network failure: Jarvis says a distinct connection message, never "I didn't catch that."
- Verify PyAudio installs cleanly on the Windows partition before anything else.

### 3.3 LLM layer

- Interface: interpret(text) returns a Plan. One class per provider (Gemini first, NIM as backup).
- Output is strict JSON, not free text: a speech string for what Jarvis says back, and a list of steps, each with a tool name and arguments.
- Temperature 0, timeout about 8 s, one retry. On failure Jarvis says it could not reach its brain and to try again.
- Invalid JSON is rejected and treated as a failed command. Never guess.
- Risk level is not decided by the model. The tool layer holds a fixed table and looks up each tool there, so a wrong or manipulated output cannot downgrade a risky action.
- Every request logs the transcript, raw model output, parsed steps, latency and outcome.
- Before each session, send a test request to confirm the key works.

### 3.4 Tool layer

Each core function is a registered tool with a fixed name and typed arguments. The LLM can only choose from the registry. Anything else is rejected.

- open\_app and close\_app: subprocess and pywinauto.
- set\_volume and adjust\_volume: pycaw.
- set\_brightness: screen-brightness-control.
- web\_search: webbrowser.
- set\_timer and set\_reminder: threading with a spoken alert.
- get\_time\_date and answer: built-in functions and the LLM.
- voice\_note: record from the mic and save as a text file.
- media\_control: media keys through pyautogui.
- type\_text: type into the focused window with pyautogui.

### 3.5 Risk tiers and confirmation

- **Safe, runs directly:** open app, web search, volume, brightness, timers, time and date, answers, voice notes, media control.
- **Confirm first:** close app, type\_text, and any multi-step plan with more than a few steps.
- **Blocked:** deleting files, shutdown, restart, sign-out, sending messages or emails, and anything outside the registry.

Permission works through both channels, whichever comes first: Jarvis asks aloud and the HUD shows Yes and No buttons. The window times out after about 10 s and counts as no.

Spoken replies are matched on direction, not exact words:

- Yes: yes, yeah, yep, okay, sure, go ahead, do it, please do.
- No: no, nope, cancel, stop, don't, never mind.
- Unclear: ask once more, "Sorry, yes or no?" If still unclear or silent, treat it as no and say so.

Close app keeps its confirmation unless Ezz Eldin says otherwise.

### 3.6 HUD

A small always-on-top, semi-transparent customtkinter window.

- State ring: sleeping is dim grey, listening is pulsing blue, thinking is spinning, speaking is an animated waveform, error is a brief red flash.
- Two text lines: what Jarvis heard, then what it is doing or the result.
- Confirmation panel with Yes and No buttons, shown only when needed.
- Hotkey icon and a settings gear for the API key and recalibration.
- Audio cues: a chime on wake, a different tone on sleep, a soft tone on error.

tkinter must run on the main thread. The HUD polls the state queue every 50 ms or so, and the listening loop stays in its background thread.

### 3.7 First-run calibration

A guided setup that runs once, in this order:

1. **API key:** paste the Gemini key. A tiny test request reports success or failure. The key is saved with keyring.
2. **Microphone check:** the user says a sentence and the HUD shows the recognized text.
3. **Noise calibration:** one to two seconds of silence to set the energy threshold.
4. **Hotkey test:** press the hotkey. If it cannot be registered, offer an alternative.
5. **Voice test:** Jarvis speaks one line so the user can confirm audio output.

Each step shows pass or fail on the HUD. Settings allow redoing any step. A **session mode** skips setup and runs a quick self-check (key works, mic works, hotkey registered), so test participants never see the setup screen.

## 4. Suggested Project Structure

- main.py: entry point, wires everything together.
- core/state\_machine.py: states and transitions.
- core/listener.py: input interface and microphone source.
- core/recognizer.py: Recognizer interface and Google implementation.
- core/llm/: base interface, gemini.py, nim.py.
- core/tools/: registry, risk table, one module per tool group.
- core/feedback.py: text to speech and audio cues.
- ui/hud.py: customtkinter HUD and confirmation panel.
- ui/setup\_wizard.py: first-run calibration and settings.
- core/logger.py: structured command log.
- requirements.txt and README.md with setup instructions.

## 5. Build Order

Build in this order, and confirm each stage works before moving on.

1. **Environment check:** Python on Windows, PyAudio, microphone capture and recognition working.
2. **Core loop:** state machine, hotkey wake and sleep, recognizer, logger, with a console printout.
3. **Feedback:** text to speech, audio cues, and the HUD showing state and text.
4. **LLM layer:** Gemini provider, JSON plan, validation, error handling.
5. **Tool layer, priority functions:** open and close apps, volume and brightness, web search, timers and reminders, plus the risk table and confirmation flow.
6. **Remaining functions:** time, date and simple questions, voice notes, media control.
7. **Calibration and settings:** first-run wizard, keyring storage, session mode.
8. **Extras:** type\_text and other open-ended actions, best effort.
9. **Polish and pilot testing:** Ezz Eldin runs pilot tests as the only pilot tester.
10. **Packaging:** requirements, README with setup instructions, demonstration run.

The last three of the seven core functions (voice notes, music and playback control, and time, date and simple questions) are the first to trim if time gets tight.

## 6. Known Risks and Mitigations

- **Speech recognition errors:** keep the Recognizer swappable and log every attempt.
- **LLM latency and variation:** expect about one to three seconds. Use temperature 0, fixed evaluation tasks and full logging.
- **Free-tier limits and availability:** Gemini limits depend on usage tier and are visible in AI Studio. The free tier is for eligible countries, so confirm the key works from Egypt. NIM free tier is about 40 requests per minute per model but reports suggest it can be unpredictable. Keep the provider swappable and test the key before each session.
- **Hotkey conflicts:** configurable hotkey with a registration check at setup.
- **Typing into apps can fail** if the app loads slowly or another window takes focus. Consider Notepad as the safer typing target.
- **Unsafe actions:** fixed risk table, registry-only tools, blocked list.
- **Recruiting participants** is the step most likely to slip. Line them up early and prepare consent forms early.

## 7. Assumptions

- The laptop's built-in microphone is good enough.
- Participants do not create API keys. Ezz Eldin sets up the key before each session.
- A reliable internet connection is available.
- Ezz Eldin writes the report and analysis himself, with help on structure and on mapping the HCI frameworks.

## 8. Deliverables

1. Complete executable project with setup instructions and a functional demonstration.
2. A 3 to 5 minute video showing the main functionalities.
3. A 5 to 8 page report covering architecture, implementation, HCI analysis, experimental results, limitations and proposed improvements.
4. 5 to 7 slides summarizing the project and evaluation.

## 9. Parked and Open Items

- **Parked until later:** evaluation tasks and satisfaction questionnaire. Working draft: open Chrome and search for YouTube, set the volume to 30%, set a five-minute timer, record a voice note, and open Word (or Notepad) and type a sentence. Each done by voice and by keyboard and mouse, half starting each way. SUS is the proposed questionnaire.
- **Still open:** consent form and participant list (Ezz Eldin's three brothers plus at least two more people), and the session setup.
- **Final step:** Ezz Eldin gives explicit approval of this plan before implementation begins.
