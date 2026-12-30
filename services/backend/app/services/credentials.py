"""API keys, kept only in the operating system's credential store (Windows Credential Manager)."""
import os
import re

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from app.core.config import settings
from app.services.media import MediaError

# Names used in the credential store. The Gemini key is stored as "google", as it was before Gemini also wrote text.
NAMES = ("google", "openai", "runway", "elevenlabs", "tavily")
# Used only while no key is saved, for people who already keep their Gemini key in this variable.
ENVIRONMENT = {"google": "GEMINI_API_KEY"}
_KEY = re.compile(r"^[\x21-\x7e]{8,512}$")


def _unavailable(exc: Exception) -> MediaError:
    return MediaError("credential_store_unavailable", "Windows Credential Manager is not available, so API keys cannot be read or saved.", 503)


def _saved(name: str) -> str | None:
    try:
        return keyring.get_password(settings.credential_service, name) or None
    except (KeyringError, OSError) as exc:
        raise _unavailable(exc) from None


def _from_environment(name: str) -> str | None:
    value = os.environ.get(ENVIRONMENT.get(name, ""), "").strip()
    return value if _KEY.match(value) else None


def get(name: str) -> str | None:
    return _saved(name) or _from_environment(name)


def source(name: str) -> str | None:
    """Where the key comes from: "saved", the name of an environment variable, or None if there is no key."""
    return "saved" if _saved(name) else ENVIRONMENT[name] if _from_environment(name) else None


def exists(name: str) -> bool:
    return get(name) is not None


def store(name: str, key: str) -> None:
    key = key.strip()
    if not _KEY.match(key):
        raise MediaError("invalid_key", "This does not look like an API key. Paste the key without spaces or line breaks.")
    try:
        keyring.set_password(settings.credential_service, name, key)
    except (KeyringError, OSError) as exc:
        raise _unavailable(exc) from None


def delete(name: str) -> None:
    try:
        keyring.delete_password(settings.credential_service, name)
    except PasswordDeleteError:
        pass  # Already gone.
    except (KeyringError, OSError) as exc:
        raise _unavailable(exc) from None
