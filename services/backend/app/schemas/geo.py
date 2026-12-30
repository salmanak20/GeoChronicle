"""Pydantic schemas for Phase 5 geographic visualization."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.services.geo import (
    MAX_POINTS_PER_ROUTE,
    validate_geojson_geometry,
    validate_hex_color,
    validate_lat,
    validate_lon,
    validate_route_points,
)

VALID_PLACE_TYPES = {"city", "country", "region", "landmark", "strategic", "other"}
VALID_MARKER_CATEGORIES = {"capital", "city", "military", "economic", "cultural", "event", "route_point", "other"}
VALID_ROUTE_TYPES = {"military", "trade", "migration", "political", "historical", "custom"}
VALID_LINE_STYLES = {"solid", "dashed", "dotted"}
VALID_REGION_TYPES = {"country", "administrative", "historical_territory", "disputed_territory", "custom"}
VALID_BOUNDARY_STATUSES = {"reference", "historical", "disputed", "illustrative"}
VALID_LAYER_TYPES = {"base", "markers", "routes", "regions", "labels", "custom"}
VALID_ASPECT_RATIOS = {"16:9", "4:3", "1:1", "9:16", "21:9"}

MAX_LABEL_LEN = 300
MAX_NAME_LEN = 300
MAX_DESCRIPTION_LEN = 8000


def _validate_enum(value: str | None, valid: set[str], name: str) -> str | None:
    if value is not None and value not in valid:
        raise ValueError(f"{name} must be one of {sorted(valid)}")
    return value


# ── Places ────────────────────────────────────────────────────────────────────

class GeoPlaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    latitude: float
    longitude: float
    country: str | None = Field(default=None, max_length=120)
    place_type: str = "other"
    meta: dict[str, Any] = Field(default_factory=dict)
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("latitude")
    @classmethod
    def lat_range(cls, v: float) -> float:
        return validate_lat(v)

    @field_validator("longitude")
    @classmethod
    def lon_range(cls, v: float) -> float:
        return validate_lon(v)

    @field_validator("place_type")
    @classmethod
    def place_type_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_PLACE_TYPES, "place_type")  # type: ignore[return-value]


class GeoPlaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LEN)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    latitude: float | None = None
    longitude: float | None = None
    country: str | None = Field(default=None, max_length=120)
    place_type: str | None = None
    meta: dict[str, Any] | None = None
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("latitude")
    @classmethod
    def lat_range(cls, v: float | None) -> float | None:
        return validate_lat(v) if v is not None else v

    @field_validator("longitude")
    @classmethod
    def lon_range(cls, v: float | None) -> float | None:
        return validate_lon(v) if v is not None else v

    @field_validator("place_type")
    @classmethod
    def place_type_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_PLACE_TYPES, "place_type")


# ── Markers ───────────────────────────────────────────────────────────────────

class GeoMarkerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=MAX_LABEL_LEN)
    latitude: float
    longitude: float
    category: str = "other"
    color: str = Field(default="#e74c3c", max_length=16)
    size: int = Field(default=10, ge=4, le=64)
    visible: bool = True
    icon: str | None = Field(default=None, max_length=80)
    place_id: int | None = None
    claim_id: int | None = None
    source_id: int | None = None
    layer_id: int | None = None

    @field_validator("latitude")
    @classmethod
    def lat_range(cls, v: float) -> float:
        return validate_lat(v)

    @field_validator("longitude")
    @classmethod
    def lon_range(cls, v: float) -> float:
        return validate_lon(v)

    @field_validator("category")
    @classmethod
    def category_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_MARKER_CATEGORIES, "category")  # type: ignore[return-value]

    @field_validator("color")
    @classmethod
    def color_valid(cls, v: str) -> str:
        return validate_hex_color(v)


class GeoMarkerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=1, max_length=MAX_LABEL_LEN)
    latitude: float | None = None
    longitude: float | None = None
    category: str | None = None
    color: str | None = Field(default=None, max_length=16)
    size: int | None = Field(default=None, ge=4, le=64)
    visible: bool | None = None
    icon: str | None = Field(default=None, max_length=80)
    place_id: int | None = None
    claim_id: int | None = None
    source_id: int | None = None
    layer_id: int | None = None

    @field_validator("latitude")
    @classmethod
    def lat_range(cls, v: float | None) -> float | None:
        return validate_lat(v) if v is not None else v

    @field_validator("longitude")
    @classmethod
    def lon_range(cls, v: float | None) -> float | None:
        return validate_lon(v) if v is not None else v

    @field_validator("category")
    @classmethod
    def category_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_MARKER_CATEGORIES, "category")

    @field_validator("color")
    @classmethod
    def color_valid(cls, v: str | None) -> str | None:
        return validate_hex_color(v) if v is not None else v


# ── Routes ────────────────────────────────────────────────────────────────────

class GeoRouteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)
    route_type: str = "custom"
    direction: str | None = Field(default=None, max_length=16)
    color: str = Field(default="#3498db", max_length=16)
    width: int = Field(default=2, ge=1, le=20)
    line_style: str = "solid"
    points: list[Any] = Field(min_length=2, max_length=MAX_POINTS_PER_ROUTE)
    animation_meta: dict[str, Any] = Field(default_factory=dict)
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("route_type")
    @classmethod
    def route_type_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_ROUTE_TYPES, "route_type")  # type: ignore[return-value]

    @field_validator("line_style")
    @classmethod
    def line_style_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_LINE_STYLES, "line_style")  # type: ignore[return-value]

    @field_validator("color")
    @classmethod
    def color_valid(cls, v: str) -> str:
        return validate_hex_color(v)

    @field_validator("points")
    @classmethod
    def points_valid(cls, v: list[Any]) -> list[list[float]]:
        return validate_route_points(v)


class GeoRouteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LEN)
    route_type: str | None = None
    direction: str | None = Field(default=None, max_length=16)
    color: str | None = Field(default=None, max_length=16)
    width: int | None = Field(default=None, ge=1, le=20)
    line_style: str | None = None
    points: list[Any] | None = None
    animation_meta: dict[str, Any] | None = None
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("route_type")
    @classmethod
    def route_type_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_ROUTE_TYPES, "route_type")

    @field_validator("line_style")
    @classmethod
    def line_style_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_LINE_STYLES, "line_style")

    @field_validator("color")
    @classmethod
    def color_valid(cls, v: str | None) -> str | None:
        return validate_hex_color(v) if v is not None else v

    @field_validator("points")
    @classmethod
    def points_valid(cls, v: list[Any] | None) -> list[list[float]] | None:
        return validate_route_points(v) if v is not None else v


# ── Regions ───────────────────────────────────────────────────────────────────

class GeoRegionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)
    region_type: str = "custom"
    boundary_status: str = "reference"
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    geojson: dict[str, Any]
    fill_color: str = Field(default="#c4a568", max_length=16)
    fill_opacity: float = Field(default=0.28, ge=0.0, le=1.0)
    stroke_color: str = Field(default="#c4a568", max_length=16)
    stroke_width: int = Field(default=2, ge=0, le=20)
    visible: bool = True
    place_id: int | None = None
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("region_type")
    @classmethod
    def region_type_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_REGION_TYPES, "region_type")  # type: ignore[return-value]

    @field_validator("boundary_status")
    @classmethod
    def boundary_status_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_BOUNDARY_STATUSES, "boundary_status")  # type: ignore[return-value]

    @field_validator("geojson")
    @classmethod
    def geojson_valid(cls, v: dict[str, Any]) -> dict[str, Any]:
        return validate_geojson_geometry(v)

    @field_validator("fill_color", "stroke_color")
    @classmethod
    def color_valid(cls, v: str) -> str:
        return validate_hex_color(v)


class GeoRegionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LEN)
    region_type: str | None = None
    boundary_status: str | None = None
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    geojson: dict[str, Any] | None = None
    fill_color: str | None = Field(default=None, max_length=16)
    fill_opacity: float | None = Field(default=None, ge=0.0, le=1.0)
    stroke_color: str | None = Field(default=None, max_length=16)
    stroke_width: int | None = Field(default=None, ge=0, le=20)
    visible: bool | None = None
    place_id: int | None = None
    claim_id: int | None = None
    source_id: int | None = None

    @field_validator("region_type")
    @classmethod
    def region_type_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_REGION_TYPES, "region_type")

    @field_validator("boundary_status")
    @classmethod
    def boundary_status_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_BOUNDARY_STATUSES, "boundary_status")

    @field_validator("geojson")
    @classmethod
    def geojson_valid(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return validate_geojson_geometry(v) if v is not None else v

    @field_validator("fill_color", "stroke_color")
    @classmethod
    def color_valid(cls, v: str | None) -> str | None:
        return validate_hex_color(v) if v is not None else v


# ── Layers ────────────────────────────────────────────────────────────────────

class GeoLayerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    layer_type: str = "custom"
    visible: bool = True
    ordering: int = 0
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    style_config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("layer_type")
    @classmethod
    def layer_type_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_LAYER_TYPES, "layer_type")  # type: ignore[return-value]


class GeoLayerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    layer_type: str | None = None
    visible: bool | None = None
    ordering: int | None = None
    opacity: float | None = Field(default=None, ge=0.0, le=1.0)
    style_config: dict[str, Any] | None = None
    locked: bool | None = None

    @field_validator("layer_type")
    @classmethod
    def layer_type_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_LAYER_TYPES, "layer_type")


class GeoLayerReorder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layer_ids: list[int] = Field(min_length=1, max_length=20)


# ── Scenes ────────────────────────────────────────────────────────────────────

MAX_KEYFRAMES = 50
MAX_CAMERA_MS = 10 * 60 * 1000
MIN_KEYFRAME_GAP_MS = 100
MAX_PICTURES = 8


class CameraKeyframe(BaseModel):
    """Where the camera is at one moment. `easing` and `path` describe how it arrives there."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    time_ms: int = Field(ge=0, le=MAX_CAMERA_MS)
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    zoom: float = Field(ge=0, le=18)
    bearing: float = Field(default=0.0, ge=-360, le=360)
    easing: Literal["linear", "smooth", "ease_in", "ease_out"] = "smooth"
    path: Literal["direct", "fly"] = "direct"


class Camera(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keyframes: list[CameraKeyframe] = Field(min_length=1, max_length=MAX_KEYFRAMES)

    @model_validator(mode="after")
    def check_order(self):
        times = [frame.time_ms for frame in self.keyframes]
        if times[0] != 0:
            raise ValueError("The first camera keyframe must be at the start")
        if any(later - earlier < MIN_KEYFRAME_GAP_MS for earlier, later in zip(times, times[1:])):
            raise ValueError("Camera keyframes must be in order and at least 0.1 seconds apart")
        return self


class MapPicture(BaseModel):
    """A picture from the project's media, standing above a place on the map."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    uid: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,40}$")]
    asset_id: int = Field(gt=0)
    lat: float = Field(ge=-85, le=85)
    lon: float = Field(ge=-180, le=180)
    width: float = Field(default=22, ge=5, le=80)
    opacity: float = Field(default=1.0, ge=0, le=1)
    visible: bool = True


class PresetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preset: str = Field(min_length=1, max_length=40)
    duration_ms: int = Field(ge=2000, le=MAX_CAMERA_MS)
    country: str | None = Field(default=None, max_length=120)
    region_id: int | None = Field(default=None, gt=0)
    route_id: int | None = Field(default=None, gt=0)
    marker_id: int | None = Field(default=None, gt=0)


class SavedPresetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    camera: Camera


class SavedPresetApply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recentre: bool = False


class GeoSceneCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    center_lat: float = 20.0
    center_lon: float = 0.0
    zoom: float = Field(default=2.0, ge=0, le=22)
    bearing: float = Field(default=0.0, ge=-180, le=180)
    pitch: float = Field(default=0.0, ge=0, le=85)
    aspect_ratio: str = "16:9"
    storyboard_scene_id: int | None = None
    camera: Camera | None = None
    overlays: list[MapPicture] | None = Field(default=None, max_length=MAX_PICTURES)

    @field_validator("center_lat")
    @classmethod
    def lat_range(cls, v: float) -> float:
        return validate_lat(v)

    @field_validator("center_lon")
    @classmethod
    def lon_range(cls, v: float) -> float:
        return validate_lon(v)

    @field_validator("aspect_ratio")
    @classmethod
    def aspect_ratio_valid(cls, v: str) -> str:
        return _validate_enum(v, VALID_ASPECT_RATIOS, "aspect_ratio")  # type: ignore[return-value]


class GeoSceneUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=MAX_NAME_LEN)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LEN)
    center_lat: float | None = None
    center_lon: float | None = None
    zoom: float | None = Field(default=None, ge=0, le=22)
    bearing: float | None = Field(default=None, ge=-180, le=180)
    pitch: float | None = Field(default=None, ge=0, le=85)
    aspect_ratio: str | None = None
    storyboard_scene_id: int | None = None
    camera: Camera | None = None
    overlays: list[MapPicture] | None = Field(default=None, max_length=MAX_PICTURES)

    @field_validator("center_lat")
    @classmethod
    def lat_range(cls, v: float | None) -> float | None:
        return validate_lat(v) if v is not None else v

    @field_validator("center_lon")
    @classmethod
    def lon_range(cls, v: float | None) -> float | None:
        return validate_lon(v) if v is not None else v

    @field_validator("aspect_ratio")
    @classmethod
    def aspect_ratio_valid(cls, v: str | None) -> str | None:
        return _validate_enum(v, VALID_ASPECT_RATIOS, "aspect_ratio")
