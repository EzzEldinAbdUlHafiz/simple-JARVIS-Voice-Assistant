"""Application configuration.

Holds hotkey, thresholds, timeouts, the fixed risk table, and the
yes/no word lists. This is the single source of truth for constants.
"""

# --- Global hotkey (toggles SLEEPING <-> LISTENING) ---
DEFAULT_HOTKEY = "ctrl+alt+j"

# --- Speech recognition settings ---
PAUSE_THRESHOLD = 1.5          # seconds of silence to end a phrase
PHRASE_TIME_LIMIT = 10.0       # maximum phrase length in seconds
LISTEN_TIMEOUT = 10.0          # seconds to wait for a phrase start

# --- LLM settings ---
LLM_TIMEOUT = 15.0             # seconds per LLM request
LLM_RETRIES = 2                # retries on timeout/failure before giving up
LLM_PROVIDER = "gemini"        # "gemini" | "nim"
LLM_MODEL = "gemini-3.5-flash-lite" # Gemini model name (configurable per region/availability)

# --- LLM failure spoken messages (distinct per failure mode) ---
MSG_LLM_MISSING_KEY = "I need an API key before I can answer."
MSG_LLM_BAD_KEY = "My API key is not valid."
MSG_LLM_RATE_LIMIT = "I've reached my request limit. Try again later."
MSG_LLM_TIMEOUT = "I couldn't reach my brain in time. Try again."
MSG_LLM_NETWORK = "I'm not connected to the internet."
MSG_LLM_MODEL_ERROR = "My model is not available. Try again later."
MSG_LLM_INVALID_RESPONSE = "I couldn't work that out. Try again."

# --- Feedback / confirmation settings ---
CONFIRMATION_TIMEOUT = 10.0    # seconds to wait for yes/no before treating as no
UNCLEAR_COOLDOWN = 4.0         # seconds before repeating "I didn't catch that" (spoken only)

# --- Cooldowns for spoken messages (seconds) ---
SERVICE_FAILURE_COOLDOWN = 10.0   # "I can't reach the speech service."
MIC_ERROR_COOLDOWN = 10.0         # "I can't access the microphone."
# --- TTS settings ---
TTS_VOICE = None                  # None -> pyttsx3 default (prefer offline Windows voice)
TTS_RATE = 175                    # words per minute
TTS_VOLUME = 1.0                  # 0.0 to 1.0
# --- Audio cue settings (WAVs generated with wave + struct) ---
WAKE_CUE_FREQS = (440.0, 660.0)   # rising two-tone chime
WAKE_CUE_DUR = 0.15               # seconds per tone
SLEEP_CUE_FREQS = (440.0, 293.0)  # falling tone
SLEEP_CUE_DUR = 0.15              # seconds per tone
ERROR_CUE_FREQS = (220.0,)        # soft low tone
ERROR_CUE_DUR = 0.30              # seconds
CUE_VOLUME = 0.25                 # amplitude 0.0 to 1.0
# --- Speaking tail delay ---
SPEAKING_TAIL_DELAY = 0.25        # seconds after speech ends before re-entering LISTENING
# --- Spoken messages ---
MSG_UNINTELLIGIBLE = "I didn't catch that."
MSG_SERVICE_FAILURE = "I can't reach the speech service. Check your connection."
MSG_MIC_ERROR = "I can't access the microphone."

# --- Hardening: timeouts, backoffs and crash reporting ---
RECOGNITION_TIMEOUT = 10.0      # seconds for one Google recognition request
MIC_ERROR_BACKOFF = 2.0         # seconds between capture retries after a mic error
LOOP_ERROR_BACKOFF = 1.0        # seconds after an unexpected loop exception
CRASH_SPEAK_COOLDOWN = 30.0     # minimum seconds between spoken crash notices

# --- Additional spoken messages (Step 12 hardening) ---
MSG_CONFIRM_TIMEOUT = "No answer, so I cancelled it."
MSG_INTERNAL_ERROR = "Something went wrong, but I'm still running."
MSG_AUDIO_UNAVAILABLE = "I can't find an audio output device."
MSG_BRIGHTNESS_UNSUPPORTED = "I can't control the brightness on this display."
MSG_TOOL_FAILED = "Something went wrong while doing that."
MSG_TTS_UNAVAILABLE = "Voice output is unavailable."
MSG_HOTKEY_FALLBACK = "That hotkey is taken. I'm using {hotkey} instead."
# --- Yes / No word lists (direction matching, not exact words) ---
YES_WORDS = {"yes", "yeah", "yep", "okay", "sure", "go ahead", "do it", "please do"}
NO_WORDS = {"no", "nope", "cancel", "stop", "don't", "never mind"}

# --- Fixed risk table: tool name -> tier (safe / confirm / blocked) ---
# The LLM never decides risk; this table is authoritative.
RISK_TABLE = {
    "open_app": "safe",
    "close_app": "confirm",
    "set_volume": "safe",
    "adjust_volume": "safe",
    "set_brightness": "safe",
    "web_search": "safe",
    "set_timer": "safe",
    "set_reminder": "safe",
    "get_time_date": "safe",
    "answer": "safe",
    "voice_note": "safe",
    "media_control": "safe",
    "type_text": "confirm",
}

# Plans with more than this many steps are forced to confirm, regardless of tools.
MAX_SAFE_STEPS = 3

# --- App data directory (calibration, logs, notes, timers) ---
import os
from pathlib import Path

_APPDATA = os.environ.get("APPDATA")
APP_DATA_DIR = Path(_APPDATA) / "Jarvis" if _APPDATA else Path(__file__).resolve().parent.parent / "data"
CALIBRATION_PATH = APP_DATA_DIR / "calibration.json"
LOG_PATH = APP_DATA_DIR / "commands.jsonl"
SETTINGS_PATH = APP_DATA_DIR / "settings.json"

# --- Hotkey alternatives offered when the configured hotkey fails ---
HOTKEY_ALTERNATIVES = [
    "ctrl+alt+j",
    "ctrl+shift+j",
    "alt+shift+j",
    "ctrl+alt+k",
]

# --- Session mode: skip the wizard and run a quick self-check ---
# The --session command line argument overrides this.
SESSION_MODE = False

# --- Recognition result clamping ---
MIC_ENERGY_MIN = 50
MIC_ENERGY_MAX = 10000

# --- HUD window constants ---
HUD_WIDTH = 400
HUD_HEIGHT = 200
HUD_ALPHA = 1.0
HUD_CORNER = "bottom-right"   # "bottom-right" | "bottom-left" | "top-right" | "top-left"
HUD_RING_SIZE = 80            # canvas size for the state ring (px)
HUD_ANIM_INTERVAL_MS = 33     # ~30 fps animation tick
HUD_QUEUE_POLL_MS = 50        # event queue poll interval
HUD_BORDERLESS = False        # False = normal window with title bar + taskbar entry

# --- HUD colours ---
HUD_COLOR_SLEEPING = "#555555"      # dim grey
HUD_COLOR_LISTENING = "#3b82f6"     # blue
HUD_COLOR_PROCESSING = "#6366f1"    # indigo
HUD_COLOR_SPEAKING = "#10b981"      # green
HUD_COLOR_ERROR = "#ef4444"         # red
HUD_COLOR_TEXT_DIM = "#9ca3af"      # dim line 1 (heard)
HUD_COLOR_TEXT_BRIGHT = "#ffffff"   # bright line 2 (status)
HUD_COLOR_FOOTER = "#6b7280"        # footer label

# --- Error flash ---
ERROR_FLASH_SECONDS = 0.6

# --- Confirmation panel ---
CONFIRM_DEFAULT_TIMEOUT = 10.0   # seconds before auto-treat as no
