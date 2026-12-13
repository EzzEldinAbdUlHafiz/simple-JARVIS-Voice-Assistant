"""Settings persistence for non-secret user preferences.

Stores the hotkey and LLM provider in ``%APPDATA%/Jarvis/settings.json``.
The API key is NOT stored here — it lives in Windows Credential Manager
through :mod:`core.secrets`. The microphone calibration threshold lives
in ``calibration.json``.

Missing or corrupt files fall back to safe defaults. ``save()`` writes
atomically (temporary file + ``os.replace``) and never raises.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import config

log = logging.getLogger(__name__)

# The only provider that is functional right now (NIM is still a stub and
# is disabled in the settings UI until it is implemented).
VALID_PROVIDERS = {"gemini"}


@dataclass
class Settings:
    """User preferences persisted between launches."""

    hotkey: str = config.DEFAULT_HOTKEY
    llm_provider: str = config.LLM_PROVIDER


class SettingsStore:
    """Loads and saves user settings as JSON. Never raises.

    Parameters
    ----------
    path:
        JSON file location (default ``config.SETTINGS_PATH``).
    """

    def __init__(self, path: Path = config.SETTINGS_PATH) -> None:
        self.path = path

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------

    def load(self) -> Settings:
        """Load settings, falling back to defaults for anything invalid.

        A missing file is normal (first run). A corrupt or wrongly typed
        value never raises — the default is used instead, so the app can
        always start.
        """
        settings = Settings()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except FileNotFoundError:
            return settings
        except Exception:
            log.warning("Could not read settings file %s; using defaults.", self.path)
            return settings

        if not isinstance(data, dict):
            log.warning("Settings file %s is not an object; using defaults.", self.path)
            return settings

        hotkey = data.get("hotkey")
        if isinstance(hotkey, str) and hotkey.strip():
            settings.hotkey = hotkey.strip()

        provider = data.get("llm_provider")
        if provider in VALID_PROVIDERS:
            settings.llm_provider = provider
        elif provider is not None:
            # NIM is stored only for future use; for now it falls back so
            # a stale settings file can never break startup.
            log.warning(
                "Settings llm_provider %r is not available; using %r.",
                provider,
                settings.llm_provider,
            )
        return settings

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def save(self, settings: Settings) -> bool:
        """Persist settings atomically. Returns True on success.

        Writes to a temporary file in the same directory and then
        ``os.replace``s it over the target, so a crash mid-write can
        never corrupt an existing settings file.
        """
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.path.parent), prefix="settings", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(asdict(settings), f, indent=2)
                os.replace(tmp_name, self.path)
            except Exception:
                # Clean up the temporary file if the replace failed.
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            return True
        except Exception:
            log.exception("Failed to save settings to %s", self.path)
            return False
