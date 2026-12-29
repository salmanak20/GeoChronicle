"""Phase 6 request schemas. Times are whole milliseconds."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MAX_TIMELINE_MS = 4 * 60 * 60 * 1000
MIN_CLIP_MS = 100
MAX_TRACKS = 24
MAX_MEDIA_CLIPS = 500
MAX_SUBTITLES = 2000

Uid = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,40}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SubtitleStyle(Strict):
    font_size: int = Field(default=48, ge=20, le=120)
    color: Colour = "#ffffff"
    background: Literal["none", "outline", "box"] = "outline"
    background_color: Colour = "#000000"
    position: Literal["top", "middle", "bottom"] = "bottom"


class ExportSettings(Strict):
    resolution: Literal["720p", "1080p"] = "1080p"
    fps: Literal[24, 25, 30] = 30
    quality: Literal["draft", "standard", "high"] = "standard"


class ClipIn(Strict):
    uid: Uid
    kind: Literal["asset", "storyboard_scene", "geo_scene", "narration", "subtitle"]
    asset_id: int | None = Field(default=None, gt=0)
    storyboard_scene_id: int | None = Field(default=None, gt=0)
    geo_scene_id: int | None = Field(default=None, gt=0)
    narration_segment_id: int | None = Field(default=None, gt=0)
    label: str = Field(default="", max_length=300)
    text: str = Field(default="", max_length=20000)
    start_ms: int = Field(ge=0, le=MAX_TIMELINE_MS)
    duration_ms: int = Field(ge=MIN_CLIP_MS, le=MAX_TIMELINE_MS)
    source_in_ms: int = Field(default=0, ge=0, le=MAX_TIMELINE_MS)
    volume: float = Field(default=1.0, ge=0, le=2)
    muted: bool = False
    fade_in_ms: int = Field(default=0, ge=0, le=60_000)
    fade_out_ms: int = Field(default=0, ge=0, le=60_000)
    crossfade_ms: int = Field(default=0, ge=0, le=60_000)
    fit: Literal["contain", "cover"] = "contain"

    @model_validator(mode="after")
    def check_timing(self):
        if self.start_ms + self.duration_ms > MAX_TIMELINE_MS:
            raise ValueError("Timelines can be at most 4 hours long")
        if self.crossfade_ms and self.fade_in_ms:
            raise ValueError("A clip can start with a crossfade or a fade in, not both")
        if self.crossfade_ms + self.fade_in_ms + self.fade_out_ms > self.duration_ms:
            raise ValueError("Transitions cannot be longer than the clip")
        if self.kind == "subtitle" and not self.text.strip():
            raise ValueError("Subtitle text cannot be blank")
        return self


class TrackIn(Strict):
    uid: Uid
    kind: Literal["visual", "audio", "subtitle"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    hidden: bool = False
    muted: bool = False
    clips: list[ClipIn] = Field(default_factory=list, max_length=MAX_SUBTITLES)


class TimelineCreate(Strict):
    name: Name = "Main timeline"


class TimelineSave(Strict):
    revision: int = Field(ge=1)
    name: Name
    subtitle_style: SubtitleStyle
    export_settings: ExportSettings
    tracks: list[TrackIn] = Field(max_length=MAX_TRACKS)


class AssetImport(Strict):
    path: str = Field(min_length=1, max_length=4096)


class RenderRequest(Strict):
    kind: Literal["final", "preview"] = "final"
    start_ms: int = Field(default=0, ge=0, le=MAX_TIMELINE_MS)
    end_ms: int | None = Field(default=None, gt=0, le=MAX_TIMELINE_MS)
