"""AI generation and provider requests. What each model accepts is checked against its capabilities."""
from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints

from app.schemas.production import Strict

Kind = Literal["image", "video", "speech"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class VoiceSettings(Strict):
    stability: float | None = Field(default=None, ge=0, le=1)
    similarity_boost: float | None = Field(default=None, ge=0, le=1)
    style: float | None = Field(default=None, ge=0, le=1)


class GenerationRequest(Strict):
    kind: Kind
    provider: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
    model: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,120}$")]
    prompt: str = Field(min_length=1, max_length=40_000)
    negative_prompt: str | None = Field(default=None, max_length=1000)
    aspect: Annotated[str, StringConstraints(pattern=r"^\d{1,2}:\d{1,2}$")] | None = None
    resolution: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z]{2,6}$")] | None = None
    quality: Annotated[str, StringConstraints(pattern=r"^[a-z]{1,10}$")] | None = None
    count: int = Field(default=1, ge=1, le=10)
    duration: int | None = Field(default=None, ge=1, le=60)
    audio: bool = False
    voice: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")] | None = None
    voice_name: Short | None = None
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}$")] | None = None
    speed: float = Field(default=1.0, ge=0.25, le=4)
    style: str | None = Field(default=None, max_length=500)
    voice_settings: VoiceSettings | None = None
    image_asset_id: int | None = Field(default=None, gt=0)
    narration_segment_id: int | None = Field(default=None, gt=0)


class ProviderUpdate(Strict):
    enabled: bool


class DefaultChoice(Strict):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)


class DefaultUpdate(Strict):
    kind: Kind
    choice: DefaultChoice | None


class CredentialUpdate(Strict):
    # SecretStr keeps the key out of tracebacks and debug output.
    key: SecretStr = Field(min_length=1, max_length=600)
