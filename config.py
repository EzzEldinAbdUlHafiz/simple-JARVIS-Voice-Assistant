"""Application configuration.

Holds hotkey, thresholds, timeouts, the fixed risk table, and the
yes/no word lists. This is the single source of truth for constants.
"""

# --- Global hotkey (toggles SLEEPING <-> LISTENING) ---
DEFAULT_HOTKEY = "ctrl+alt+j"

# --- Speech recognition settings ---
PAUSE_THRESHOLD = 0.8          # seconds of silence to end a phrase
PHRASE_TIME_LIMIT = 10.0       # maximum phrase length in seconds
LISTEN_TIMEOUT = 5.0           # seconds to wait for a phrase start

# --- LLM settings ---
LLM_TIMEOUT = 8.0              # seconds per LLM request
LLM_RETRIES = 1

# --- Feedback / confirmation settings ---
CONFIRMATION_TIMEOUT = 10.0    # seconds to wait for yes/no before treating as no
UNCLEAR_COOLDOWN = 4.0         # seconds before repeating "I didn't catch that"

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

# --- Recognition result clamping ---
MIC_ENERGY_MIN = 50
MIC_ENERGY_MAX = 10000
