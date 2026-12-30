from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from pydantic import field_validator, model_validator

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

StoryboardTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ResearchStart(BaseModel):
    topic: str | None = Field(default=None, max_length=500)
    source_limit: int = Field(default=8, ge=1, le=10)
    include_primary_sources: bool = True
    region: str | None = Field(default=None, max_length=120)
    date_range: str | None = Field(default=None, max_length=120)
    # Pages that Gemini should read. It accepts at most 20 in one request.
    source_urls: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2048)]] = Field(default_factory=list, max_length=20)

    @field_validator("source_urls")
    @classmethod
    def public_addresses(cls, value: list[str]) -> list[str]:
        for url in value:
            try:
                parts = urlsplit(url)
                host = (parts.hostname or "").rstrip(".")
            except ValueError:
                host = ""
            if not host or parts.scheme not in ("http", "https") or parts.username or any(char.isspace() for char in url):
                raise ValueError("Use full web addresses that start with https://")
            if "." not in host or host.endswith((".local", ".internal", ".localhost")) or host.replace(".", "").isdigit():
                raise ValueError("Only public web pages can be read")
        return value


class ResearchStatus(BaseModel):
    id: int
    project_id: int
    topic: str
    configuration: dict
    status: str
    progress: str | None
    error: str | None
    overview: str | None = None
    perspectives: list[str] = Field(default_factory=list)
    events: list[dict] = Field(default_factory=list)
    basis: str = "sources"
    unread_links: list[dict] = Field(default_factory=list)
    note: str | None = None
    created_at: str
    completed_at: str | None


class SourceOut(BaseModel):
    id: int
    title: str
    url: str
    publisher: str | None
    author: str | None
    publication_date: str | None
    retrieved_at: datetime
    source_type: str
    content: str | None
    summary: str | None
    reliability_assessment: str | None
    provenance: dict

    model_config = ConfigDict(from_attributes=True)

    @field_validator("retrieved_at")
    @classmethod
    def retrieved_at_is_utc(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)


class ClaimOut(BaseModel):
    id: int
    session_id: int
    text: str
    category: str
    verification_status: str
    confidence: float | None
    reviewer_notes: str | None
    uncertainty: str | None = None
    sources: list[dict]


class ClaimReview(BaseModel):
    verification_status: Literal["unverified", "supported", "partially_supported", "disputed", "contradicted", "insufficient_evidence"] | None = None
    reviewer_notes: str | None = Field(default=None, max_length=4000)


class ScriptGenerate(BaseModel):
    research_session_id: int | None = None
    audience: str = Field(default="general audience", max_length=300)
    narrative_structure: str = Field(default="documentary", max_length=120)


class SectionUpdate(BaseModel):
    content: str = Field(max_length=12000)
    change_note: str = Field(default="Edited section", max_length=300)


class SectionApproval(BaseModel):
    approved: bool


class StoryboardDetails(BaseModel):
    title: StoryboardTitle
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class StoryboardCreate(StoryboardDetails):
    script_id: int | None = None


class SceneCreate(BaseModel):
    title: StoryboardTitle
    narration_text: str = Field(default="", max_length=12000)
    description: str = Field(default="", max_length=8000)
    duration_seconds: int = Field(default=20, ge=1, le=600)


class SceneUpdate(BaseModel):
    title: StoryboardTitle
    script_section_key: str | None = Field(default=None, max_length=40)
    narration_text: str = Field(default="", max_length=12000)
    description: str = Field(default="", max_length=8000)
    duration_seconds: int = Field(ge=1, le=600)
    visual_direction: str = Field(default="", max_length=8000)
    historical_events: list[str] = Field(default_factory=list, max_length=20)
    geographic_references: list[str] = Field(default_factory=list, max_length=20)
    claim_ids: list[int] = Field(default_factory=list, max_length=50)
    source_ids: list[int] = Field(default_factory=list, max_length=50)
    transition_suggestion: str | None = Field(default=None, max_length=300)


class NarrationConfig(BaseModel):
    words_per_minute: int = Field(default=145, ge=80, le=250)


class NarrationSegmentUpdate(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    words_per_minute: int = Field(default=145, ge=80, le=250)


class ProviderConfigurationUpdate(BaseModel):
    search_provider: Literal["none", "tavily"] | None = None
    search_endpoint: str | None = Field(default=None, max_length=500)
    ai_provider: Literal["none", "gemini", "openai_compatible"] | None = None
    ai_endpoint: str | None = Field(default=None, max_length=500)
    ai_model: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("search_endpoint", "ai_endpoint")
    @classmethod
    def safe_endpoint(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not (value.startswith("https://") or value.startswith(("http://127.0.0.1:", "http://localhost:"))):
            raise ValueError("Provider endpoints must use HTTPS, or loopback HTTP for local development")
        return value

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one provider setting must be provided")
        return self
