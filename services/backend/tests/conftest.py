"""Isolation for every backend test.

Nothing here may touch the user's library, credentials, or the internet. The data folder is replaced before
the application is imported, `app.core.paths.guard` refuses the real folder while pytest is loaded, and the
session fails if the real database changed while the tests ran.
"""
import hashlib
import os
import socket
import tempfile
from pathlib import Path

for name in [key for key in os.environ if key.startswith("GEOCHRONICLE_")]:
    del os.environ[name]
os.environ.pop("GEMINI_API_KEY", None)  # Tests must never find a real key.
_scratch = tempfile.TemporaryDirectory(prefix="geochronicle-tests-", ignore_cleanup_errors=True)
os.environ["GEOCHRONICLE_TEST_MODE"] = "1"
os.environ["GEOCHRONICLE_DATA_DIR"] = _scratch.name
os.environ["GEOCHRONICLE_CREDENTIAL_SERVICE"] = "GeoChronicle-tests"

import keyring  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from keyring.backend import KeyringBackend  # noqa: E402
from keyring.errors import PasswordDeleteError  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.paths import default_data_dir  # noqa: E402
from app.main import app  # noqa: E402


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[service, username] = password

    def delete_password(self, service, username):
        if self.values.pop((service, username), None) is None:
            raise PasswordDeleteError("not stored")


keyring.set_keyring(MemoryKeyring())


def _real_library() -> dict[str, tuple[int, str]]:
    """Size and hash of the real database files, read without opening them as a database."""
    folder = default_data_dir()
    return {file.name: (file.stat().st_size, hashlib.sha256(file.read_bytes()).hexdigest()) for file in sorted(folder.glob("geochronicle.db*")) if file.is_file()}


@pytest.fixture(scope="session", autouse=True)
def real_library_is_untouched():
    before = _real_library()
    yield
    assert _real_library() == before, "The user's real GeoChronicle database changed while the tests ran"


@pytest.fixture(autouse=True)
def isolated_machine(monkeypatch):
    """A fresh credential store, and no connections beyond this computer."""
    keyring.set_keyring(MemoryKeyring())
    connect = socket.socket.connect

    def local_only(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"Tests may not connect to {address[0]}")
        return connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'isolated.db'}")
    monkeypatch.setattr(settings, "auth_token", "test-only-token")
    monkeypatch.setattr(settings, "search_provider", "none")
    monkeypatch.setattr(settings, "search_endpoint", "https://api.tavily.com/search")
    monkeypatch.setattr(settings, "ai_provider", "none")
    monkeypatch.setattr(settings, "ai_endpoint", "https://api.openai.com/v1/chat/completions")
    monkeypatch.setattr(settings, "ai_model", "gpt-4o-mini")
    with TestClient(app) as test_client:
        yield test_client
