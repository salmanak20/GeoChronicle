"""API keys, kept only in the operating system's credential store (Windows Credential Manager)."""
import re

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from app.core.config import settings
from app.services.media import MediaError

# Names used in the credential store. OpenAI's key also serves research and scripts.
NAMES = ("openai", "google", "runway", "elevenlabs", "tavily")
_KEY = re.compile(r"^[\x21-\x7e]{8,512}$")


def _unavailable(exc: Exception) -> MediaError:
    return MediaError("credential_store_unavailable", "Windows Credential Manager is not available, so API keys cannot be read or saved.", 503)


def get(name: str) -> str | None:
    try:
        return keyring.get_password(settings.credential_service, name) or None
    except (KeyringError, OSError) as exc:
        raise _unavailable(exc) from None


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
