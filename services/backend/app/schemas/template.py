"""Timeline templates. A template is checked as strictly as a saved timeline, so using one cannot create a broken project."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.schemas.geo import Camera
from app.schemas.production import (
    MAX_CHAPTERS, MAX_MEDIA_CLIPS, MAX_TIMELINE_MS, MAX_TRACKS, ClipIn, Effects, ExportSettings, Name, Strict, SubtitleStyle, TextStyle,
)
from app.schemas.project import ProjectFields

FORMAT = "geochronicle-template"
VERSION = 1
MAX_MAPS = 40

Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
TextPreset = Literal["title", "heading", "lower_third", "location", "date", "caption", "history"]


class TemplateMap(Strict):
    """A map to create with the project: a place to look at, without markers, routes, or borders."""

    key: Key
    name: Name
    center_lat: float = Field(ge=-85, le=85)
    center_lon: float = Field(ge=-180, le=180)
    zoom: float = Field(ge=0, le=18)
    camera: Camera | None = None


class TemplateClip(Strict):
    """Text or a map. Templates never refer to media files, because those belong to one project."""

    kind: Literal["text", "map"]
    map: Key | None = None
    label: str = Field(default="", max_length=300)
    text: str = Field(default="", max_length=1000)
    start_ms: int = Field(ge=0, le=MAX_TIMELINE_MS)
    duration_ms: int = Field(ge=100, le=MAX_TIMELINE_MS)
    fade_in_ms: int = Field(default=0, ge=0, le=60_000)
    fade_out_ms: int = Field(default=0, ge=0, le=60_000)
    crossfade_ms: int = Field(default=0, ge=0, le=60_000)
    effects: Effects = Field(default_factory=Effects)
    text_style: TextStyle | None = None

    @model_validator(mode="after")
    def check(self):
        if (self.kind == "map") != (self.map is not None):
            raise ValueError("A map clip names one of the template's maps, and only a map clip does")
        self.clip("check-0001", {self.map: 1} if self.map else {})
        return self

    def clip(self, uid: str, maps: dict[str, int]) -> ClipIn:
        fields = self.model_dump(exclude={"kind", "map"})
        return ClipIn(uid=uid, **fields, **({"kind": "geo_scene", "geo_scene_id": maps[self.map]} if self.kind == "map" else {"kind": "text"}))


class TemplateTrack(Strict):
    kind: Literal["visual", "audio", "subtitle"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    role: Literal["standard", "narration", "music"] = "standard"
    volume: float = Field(default=1.0, ge=0, le=2)
    duck: bool = False
    clips: list[TemplateClip] = Field(default_factory=list, max_length=MAX_MEDIA_CLIPS)

    @model_validator(mode="after")
    def check(self):
        if self.clips and self.kind != "visual":
            raise ValueError("Only picture tracks can hold clips in a template")
        if self.kind != "audio" and (self.role != "standard" or self.duck):
            raise ValueError("Only audio tracks can be for narration or music")
        self.clips = sorted(self.clips, key=lambda clip: clip.start_ms)
        previous = None
        for clip in self.clips:
            end = previous.start_ms + previous.duration_ms if previous else 0
            if clip.start_ms < end:
                raise ValueError(f"Clips overlap on the track “{self.name}”")
            if clip.crossfade_ms and (previous is None or clip.start_ms > end + 20 or clip.crossfade_ms > previous.duration_ms or previous.fade_out_ms):
                raise ValueError(f"A crossfade on the track “{self.name}” has no suitable clip before it")
            previous = clip
        return self


class TemplateChapter(Strict):
    title: Name
    start_ms: int = Field(ge=0, le=MAX_TIMELINE_MS)


class TemplateDefaults(Strict):
    """Used by the editor for clips added later."""

    text_styles: dict[TextPreset, TextStyle] = Field(default_factory=dict)
    transition: Literal["none", "crossfade", "dissolve"] = "none"
    transition_ms: int = Field(default=0, ge=0, le=5000)
    picture_ms: int = Field(default=5000, ge=500, le=60_000)
    look: Effects = Field(default_factory=Effects)

    @model_validator(mode="after")
    def check(self):
        if any(style.preset != name for name, style in self.text_styles.items()):
            raise ValueError("Each title style must be stored under its own name")
        return self


class TemplateSettings(Strict):
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3"] = "16:9"
    visual_style: Literal["hybrid", "cinematic", "animated_maps"] = "hybrid"
    export: ExportSettings = Field(default_factory=ExportSettings)
    subtitles: SubtitleStyle = Field(default_factory=SubtitleStyle)


class TemplateDocument(Strict):
    settings: TemplateSettings = Field(default_factory=TemplateSettings)
    maps: list[TemplateMap] = Field(default_factory=list, max_length=MAX_MAPS)
    tracks: list[TemplateTrack] = Field(min_length=1, max_length=MAX_TRACKS)
    chapters: list[TemplateChapter] = Field(default_factory=list, max_length=MAX_CHAPTERS)
    defaults: TemplateDefaults = Field(default_factory=TemplateDefaults)

    @model_validator(mode="after")
    def check(self):
        keys = [row.key for row in self.maps]
        clips = [clip for track in self.tracks for clip in track.clips]
        if len(set(keys)) != len(keys):
            raise ValueError("Maps in a template need different keys")
        if missing := {clip.map for clip in clips if clip.map} - set(keys):
            raise ValueError(f"The template uses a map that it does not contain: {sorted(missing)[0]}")
        if not any(track.kind == "visual" for track in self.tracks):
            raise ValueError("A template needs at least one picture track")
        if len(clips) > MAX_MEDIA_CLIPS:
            raise ValueError(f"A template can hold at most {MAX_MEDIA_CLIPS} clips")
        self.chapters = sorted(self.chapters, key=lambda chapter: chapter.start_ms)
        return self


class TemplateFields(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = "Custom"


class TemplateSave(TemplateFields):
    document: TemplateDocument


class TemplateFromTimeline(TemplateFields):
    project_id: int = Field(gt=0)
    timeline_id: int = Field(gt=0)


class TemplateFile(TemplateSave):
    """The file that export writes and import reads."""

    format: Literal["geochronicle-template"]
    version: int = Field(ge=1)

    @field_validator("version")
    @classmethod
    def known_version(cls, value: int) -> int:
        if value > VERSION:
            raise ValueError("This template was made with a newer version of GeoChronicle")
        return value


class ProjectFromTemplate(ProjectFields):
    """Aspect ratio and style come from the template unless they are given."""

    aspect_ratio: str | None = Field(default=None, pattern=r"^(16:9|9:16|1:1|4:3)$")
    visual_style: str | None = Field(default=None, pattern=r"^(hybrid|cinematic|animated_maps)$")
