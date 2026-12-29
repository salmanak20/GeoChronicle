"""Production request schemas. Times are whole milliseconds; positions are percentages of the frame."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MAX_TIMELINE_MS = 4 * 60 * 60 * 1000
MIN_CLIP_MS = 100
MAX_TRACKS = 24
MAX_MEDIA_CLIPS = 500
MAX_SUBTITLES = 2000
MAX_CHAPTERS = 200
MAX_TEXT = 1000

Uid = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,40}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Font names are written into ASS styles and CSS, so separators and markup characters are refused.
FontName = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[^@,;:{}\\\"'<>\x00-\x1f][^,;:{}\\\"'<>\x00-\x1f]{0,63}$")]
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


class Placement(Strict):
    """Size and offset of a picture, relative to where its fit setting puts it."""

    scale: float = Field(default=1.0, ge=0.1, le=3)
    x: float = Field(default=0.0, ge=-100, le=100)
    y: float = Field(default=0.0, ge=-100, le=100)


class Effects(Strict):
    placement: Placement = Field(default_factory=Placement)
    # With a second placement, the picture moves from the first to the second over the clip: zooms and pans.
    move_to: Placement | None = None
    easing: Literal["linear", "smooth"] = "smooth"
    opacity: float = Field(default=1.0, ge=0, le=1)
    brightness: int = Field(default=0, ge=-100, le=100)
    contrast: int = Field(default=0, ge=-100, le=100)
    saturation: int = Field(default=0, ge=-100, le=100)
    temperature: int = Field(default=0, ge=-100, le=100)
    look: Literal["none", "warm", "cool", "faded", "sepia", "monochrome"] = "none"
    # How the clip replaces the one before it while its crossfade_ms runs.
    transition: Literal["crossfade", "dissolve"] = "crossfade"


class HistoryRange(Strict):
    """Years on a historical timeline overlay. Years BCE are negative."""

    start: int = Field(ge=-10_000, le=9999)
    end: int = Field(ge=-10_000, le=9999)
    from_year: int = Field(ge=-10_000, le=9999)
    to_year: int = Field(ge=-10_000, le=9999)

    @model_validator(mode="after")
    def check_order(self):
        if 0 in (self.start, self.end, self.from_year, self.to_year):
            raise ValueError("There is no year 0. Use -1 for 1 BCE")
        if not self.start < self.end:
            raise ValueError("The timeline must end after it starts")
        if not self.start <= self.from_year <= self.to_year <= self.end:
            raise ValueError("The highlighted years must be in order and inside the timeline")
        return self


class TextStyle(Strict):
    preset: Literal["title", "heading", "lower_third", "location", "date", "caption", "history"] = "title"
    font: FontName = "Segoe UI"
    size: int = Field(default=72, ge=12, le=300)
    detail_size: int = Field(default=60, ge=20, le=100)  # Lines after the first, as a percentage of the size.
    color: Colour = "#ffffff"
    bold: bool = False
    italic: bool = False
    align: Literal["left", "center", "right"] = "center"
    anchor: Literal["top", "middle", "bottom"] = "middle"
    x: float = Field(default=50, ge=0, le=100)
    y: float = Field(default=50, ge=0, le=100)
    width: int = Field(default=80, ge=10, le=100)
    background: Literal["none", "outline", "box"] = "none"
    background_color: Colour = "#000000"
    background_opacity: float = Field(default=0.7, ge=0, le=1)
    history: HistoryRange | None = None

    @model_validator(mode="after")
    def check_history(self):
        if (self.preset == "history") != (self.history is not None):
            raise ValueError("Only a historical timeline has a range of years")
        return self


class ClipIn(Strict):
    uid: Uid
    kind: Literal["asset", "storyboard_scene", "geo_scene", "narration", "subtitle", "text"]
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
    effects: Effects = Field(default_factory=Effects)
    text_style: TextStyle | None = None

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
        if self.kind == "text":
            if not self.text.strip():
                raise ValueError("Title text cannot be blank")
            if len(self.text) > MAX_TEXT:
                raise ValueError(f"Titles can be at most {MAX_TEXT} characters")
            self.text_style = self.text_style or TextStyle()
        elif self.text_style is not None:
            raise ValueError("Only text clips have a text style")
        return self


class TrackIn(Strict):
    uid: Uid
    kind: Literal["visual", "audio", "subtitle"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    hidden: bool = False
    muted: bool = False
    locked: bool = False
    volume: float = Field(default=1.0, ge=0, le=2)
    role: Literal["standard", "narration", "music"] = "standard"
    duck: bool = False
    clips: list[ClipIn] = Field(default_factory=list, max_length=MAX_SUBTITLES)


class Chapter(Strict):
    uid: Uid
    title: Name
    start_ms: int = Field(ge=0, le=MAX_TIMELINE_MS)


class TimelineCreate(Strict):
    name: Name = "Main timeline"


class TimelineSave(Strict):
    revision: int = Field(ge=1)
    name: Name
    subtitle_style: SubtitleStyle
    export_settings: ExportSettings
    tracks: list[TrackIn] = Field(max_length=MAX_TRACKS)
    chapters: list[Chapter] = Field(default_factory=list, max_length=MAX_CHAPTERS)


class AssetImport(Strict):
    path: str = Field(min_length=1, max_length=4096)


class RenderRequest(Strict):
    kind: Literal["final", "preview"] = "final"
    start_ms: int = Field(default=0, ge=0, le=MAX_TIMELINE_MS)
    end_ms: int | None = Field(default=None, gt=0, le=MAX_TIMELINE_MS)
