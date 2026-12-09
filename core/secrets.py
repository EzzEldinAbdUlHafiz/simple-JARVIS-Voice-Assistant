"""Keyring wrapper for the Gemini API key.

Stores and retrieves the API key in Windows Credential Manager. The key
is never stored in code or a plain text file.
"""

import keyring

SERVICE_NAME = "jarvis"
USERNAME = "gemini_api_key"


def get_key() -> str | None:
    """Retrieve the stored API key, or None if not set."""
    try:
        return keyring.get_password(SERVICE_NAME, USERNAME)
    except Exception:
        return None


def set_key(api_key: str) -> None:
    """Save the API key to Windows Credential Manager."""
    keyring.set_password(SERVICE_NAME, USERNAME, api_key)


def delete_key() -> None:
    """Delete the stored API key."""
    try:
        keyring.delete_password(SERVICE_NAME, USERNAME)
    except Exception:
        pass
