from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core import paths

SQLITE_PREFIX = "sqlite:///"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEOCHRONICLE_", extra="ignore")

    app_name: str = "GeoChronicle"
    # Everything the user creates lives below this folder. Empty means %LOCALAPPDATA%\GeoChronicle.
    data_dir: str = ""
    database_url: str = ""
    auth_token: str = ""
    port: int = 8765
    credential_service: str = "GeoChronicle"
    search_provider: str = "none"
    search_endpoint: str = "https://api.tavily.com/search"
    # Gemini writes text unless the user saved another choice. The endpoint and model below belong to "openai_compatible".
    ai_provider: str = "gemini"
    ai_endpoint: str = "https://api.openai.com/v1/chat/completions"
    ai_model: str = "gpt-4o-mini"
    provider_timeout_seconds: float = 30
    narration_words_per_minute: int = 145
    media_dir: str = ""
    ffmpeg_dir: str = ""

    def resolved_data_dir(self) -> Path:
        return paths.guard(Path(self.data_dir) if self.data_dir else paths.default_data_dir())

    def database_file(self) -> Path | None:
        """The SQLite file in use, or None for an in-memory or non-SQLite database."""
        url = self.database_url
        if not url:
            return self.resolved_data_dir() / "geochronicle.db"
        if not url.startswith(SQLITE_PREFIX) or ":memory:" in url:
            return None
        return paths.guard(Path(url.removeprefix(SQLITE_PREFIX)))

    def resolved_database_url(self) -> str:
        file = self.database_file()
        if self.database_url:
            return self.database_url
        file.parent.mkdir(parents=True, exist_ok=True)
        return SQLITE_PREFIX + file.as_posix()

    def resolved_media_dir(self) -> Path:
        # Managed media lives beside the database unless a larger drive is configured.
        if self.media_dir:
            return paths.guard(Path(self.media_dir))
        file = self.database_file()
        return (file.parent if file else self.resolved_data_dir()) / "media"


settings = Settings()
