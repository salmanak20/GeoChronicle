"""Draw maps, title cards, and subtitles with FFmpeg's libass. Titles are in `titles.py`.

One renderer serves both the editor's stills and the final video, so previews match the export, and
libass shapes complex scripts (such as Urdu) and falls back to installed Windows fonts.
"""
import hashlib
import json
import math
import re
import shutil
import threading
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core import paths
from app.core.config import settings
from app.models import GeoScene, StoryboardScene
from app.services.camera import View, unit
from app.services.media import MediaError, run_tool

FONT = "Segoe UI"
SUBPIXEL = 8  # \p4 drawings use 1/8-pixel units.
MARGIN = 40  # Shapes are clipped this far outside the frame so clip edges stay invisible.
REFERENCE_WIDTH = 800  # Saved zooms were framed in the ~520x440 px workspace map; this keeps that view inside the frame.
MAX_CACHED_STILLS = 200
# The offline Natural Earth data already ships with the desktop workspace; it is shared, not copied.
WORLD_DATA = paths.world_data_file()
_still_slots = threading.Semaphore(2)

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _style(name: str, size: float, *, colour: str = "#ffffff", outline_colour: str = "#000000", outline: float = 0, border: int = 1, align: int = 7, margins: tuple[int, int, int] = (0, 0, 0), bold: bool = False, italic: bool = False, font: str = FONT, back: str = "&H00000000") -> str:
    left, right, vertical = margins
    return f"Style: {name},{font},{size:.1f},{ass_colour(colour, style=True)},&H00FFFFFF,{ass_colour(outline_colour, style=True)},{back},{-1 if bold else 0},{-1 if italic else 0},0,0,100,100,0,0,{border},{outline:.2f},0,{align},{left},{right},{vertical},1"


def ass_colour(value: str | None, *, style: bool = False, fallback: str = "#c4a568") -> str:
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", value or "") or re.fullmatch(r"#?([0-9a-fA-F]{6})", fallback)
    red, green, blue = match.group(1)[:2], match.group(1)[2:4], match.group(1)[4:]
    return f"&H{'00' if style else ''}{blue}{green}{red}{'' if style else '&'}".upper()


def ass_text(value: str) -> str:
    """Escape user text so it can never be read as ASS markup."""
    value = value.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")
    value = "".join(ch for ch in value if ch in "\n\t" or ord(ch) >= 32)
    return "\\N".join(line.strip() for line in value.split("\n"))


def ass_time(ms: float) -> str:
    centiseconds = max(0, round(ms / 10))
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02d}:{centiseconds // 100 % 60:02d}.{centiseconds % 100:02d}"


def _event(text: str, *, layer: int = 0, style: str = "Shape", start: str = "0:00:00.00", end: str = "9:59:59.00") -> str:
    return f"Dialogue: {layer},{start},{end},{style},,0,0,0,,{text}\n"


# ── Maps ──────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _world() -> list:
    try:
        data = json.loads(WORLD_DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MediaError("map_data_missing", "The offline map data could not be read.", 500) from exc
    return [feature["geometry"] for feature in data["features"]]


@lru_cache(maxsize=1)
def countries() -> dict[str, list[tuple[float, float]]]:
    """Each country's name with the outline of its largest part, in map coordinates."""
    data = json.loads(WORLD_DATA.read_text(encoding="utf-8"))
    result = {}
    for feature in data["features"]:
        parts = _polygon_units(feature["geometry"])
        if parts:
            result[feature["properties"]["name"]] = max(parts, key=lambda part: (part.high[0] - part.low[0]) * (part.high[1] - part.low[1])).rings[0]
    return result


def _polygons(geometry: dict | None):
    kind = (geometry or {}).get("type")
    if kind == "Polygon":
        yield geometry["coordinates"]
    elif kind == "MultiPolygon":
        yield from geometry["coordinates"]
    elif kind == "Feature":
        yield from _polygons(geometry.get("geometry"))
    elif kind == "FeatureCollection":
        for feature in geometry.get("features", []):
            yield from _polygons(feature)
    elif kind == "GeometryCollection":
        for item in geometry.get("geometries", []):
            yield from _polygons(item)


def _clip(points: list[tuple[float, float]], low: tuple[float, float], high: tuple[float, float]) -> list[tuple[float, float]]:
    """Sutherland–Hodgman clipping against the padded frame."""
    for axis, bound, keep_above in ((0, low[0], True), (0, high[0], False), (1, low[1], True), (1, high[1], False)):
        clipped: list[tuple[float, float]] = []
        for index, current in enumerate(points):
            previous = points[index - 1]
            inside = (current[axis] >= bound) == keep_above or current[axis] == bound
            was_inside = (previous[axis] >= bound) == keep_above or previous[axis] == bound
            if inside != was_inside:
                ratio = (bound - previous[axis]) / (current[axis] - previous[axis])
                other = previous[1 - axis] + ratio * (current[1 - axis] - previous[1 - axis])
                clipped.append((bound, other) if axis == 0 else (other, bound))
            if inside:
                clipped.append(current)
        points = clipped
        if not points:
            return []
    return points


def _oriented(points: list[tuple[float, float]], clockwise: bool) -> list[tuple[float, float]]:
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    return points if (area > 0) == clockwise else points[::-1]


def _path(points: list[tuple[float, float]]) -> str:
    units = [f"{round((x + MARGIN) * SUBPIXEL)} {round((y + MARGIN) * SUBPIXEL)}" for x, y in points]
    return f"m {units[0]} l {' '.join(units[1:])}"


def _shape(paths: list[str], *, fill: str, opacity: float = 1.0, stroke: str | None = None, stroke_width: float = 0, layer: int = 0, **time: str) -> str:
    if not paths:
        return ""
    alpha = f"&H{round((1 - min(1, max(0, opacity))) * 255):02X}&"
    border = f"\\bord{stroke_width:.2f}\\3c{ass_colour(stroke)}" if stroke and stroke_width else "\\bord0"
    return _event(f"{{\\an7\\pos({-MARGIN},{-MARGIN})\\1c{ass_colour(fill)}\\1a{alpha}{border}\\p4}}{' '.join(paths)}{{\\p0}}", layer=layer, **time)


Ring = list[tuple[float, float]]


@dataclass(frozen=True)
class _Polygon:
    """A polygon in Mercator coordinates from 0 to 1, with its bounds."""

    rings: list[Ring]
    low: tuple[float, float]
    high: tuple[float, float]


def _polygon_units(geometry: dict | None) -> list[_Polygon]:
    result = []
    for rings in _polygons(geometry):
        units = [[unit(point[0], point[1]) for point in ring] for ring in rings if len(ring) >= 4]
        if units:
            xs, ys = [x for x, _ in units[0]], [y for _, y in units[0]]
            result.append(_Polygon(units, (min(xs), min(ys)), (max(xs), max(ys))))
    return result


@lru_cache(maxsize=1)
def _world_units() -> list[list[_Polygon]]:
    return [_polygon_units(geometry) for geometry in _world()]


class _Projection:
    """Web Mercator, as used by the Leaflet workspace, turned around the centre by the camera's bearing."""

    def __init__(self, view: View, width: int, height: int):
        self.width, self.height = width, height
        self.scale = max(width, height) / REFERENCE_WIDTH
        self.world = 256 * 2 ** view.zoom * self.scale
        self.dx, self.dy = width / 2 - view.x * self.world, height / 2 - view.y * self.world
        self.low, self.high = (-MARGIN, -MARGIN), (width + MARGIN, height + MARGIN)
        self.turn = math.radians(view.bearing % 360)
        if self.turn:
            self.cos, self.sin = math.cos(self.turn), math.sin(self.turn)
            # Everything that a turned frame can show, before turning.
            across = (abs(self.cos) * (width + 2 * MARGIN) + abs(self.sin) * (height + 2 * MARGIN)) / 2
            down = (abs(self.sin) * (width + 2 * MARGIN) + abs(self.cos) * (height + 2 * MARGIN)) / 2
            self.low, self.high = (width / 2 - across, height / 2 - down), (width / 2 + across, height / 2 + down)

    def flat(self, point: tuple[float, float]) -> tuple[float, float]:
        return point[0] * self.world + self.dx, point[1] * self.world + self.dy

    def turned(self, x: float, y: float) -> tuple[float, float]:
        if not self.turn:
            return x, y
        x, y = x - self.width / 2, y - self.height / 2
        return self.width / 2 + x * self.cos + y * self.sin, self.height / 2 - x * self.sin + y * self.cos

    def copies(self, low_x: float, high_x: float):
        """Offsets of every repeated world copy whose span reaches the frame."""
        first = math.ceil((self.low[0] - high_x) / self.world)
        last = math.floor((self.high[0] - low_x) / self.world)
        return [k * self.world for k in range(first, last + 1)]

    def outline(self, points: Ring, clockwise: bool) -> str | None:
        points = _clip(points, self.low, self.high)
        if self.turn and points:
            points = _clip([self.turned(x, y) for x, y in points], (-MARGIN, -MARGIN), (self.width + MARGIN, self.height + MARGIN))
        return _path(_oriented(points, clockwise)) if len(points) >= 3 else None

    def polygon_paths(self, polygons: list[_Polygon]) -> list[str]:
        paths = []
        for polygon in polygons:
            (left, top), (right, bottom) = self.flat(polygon.low), self.flat(polygon.high)
            if bottom < self.low[1] or top > self.high[1]:
                continue
            offsets = self.copies(left, right)
            if not offsets:
                continue
            projected = [[self.flat(point) for point in ring] for ring in polygon.rings]
            for offset in offsets:
                for index, ring in enumerate(projected):
                    # Holes wind the other way so the non-zero fill leaves them empty.
                    path = self.outline([(x + offset, y) for x, y in ring[:-1]], clockwise=index == 0)
                    if path:
                        paths.append(path)
        return paths

    def line_paths(self, points: Ring, width: float, style: str) -> list[str]:
        """Build a stroke from segment quads and round joints; ASS drawings have no open strokes."""
        paths: list[str] = []
        projected = [self.flat(point) for point in points]
        dash, gap = {"dashed": (width * 5, width * 3), "dotted": (width * 0.1, width * 2.2)}.get(style, (0, 0))
        for offset in self.copies(min(x for x, _ in projected), max(x for x, _ in projected)):
            for (x1, y1), (x2, y2) in zip(projected, projected[1:]):
                length = math.hypot(x2 - x1, y2 - y1)
                if length < 0.01:
                    continue
                ux, uy = (x2 - x1) / length, (y2 - y1) / length
                spans = [(0.0, length)]
                if dash:
                    # Only the visible part of a long line is dashed.
                    reach = math.hypot(self.width, self.height)
                    middle = (self.width / 2 - x1 - offset) * ux + (self.height / 2 - y1) * uy
                    begin, stop = max(0.0, middle - reach), min(length, middle + reach)
                    begin = math.floor(begin / (dash + gap)) * (dash + gap)
                    spans = [(begin + i * (dash + gap), min(length, begin + i * (dash + gap) + dash)) for i in range(max(0, math.ceil((stop - begin) / (dash + gap))))]
                for start, end in spans:
                    a = (x1 + offset + ux * start, y1 + uy * start)
                    b = (x1 + offset + ux * end, y1 + uy * end)
                    half = width / 2
                    capsule = [(a[0] + half * math.cos(t), a[1] + half * math.sin(t)) for t in (math.atan2(uy, ux) + math.pi / 2 + math.pi * i / 6 for i in range(7))]
                    capsule += [(b[0] + half * math.cos(t), b[1] + half * math.sin(t)) for t in (math.atan2(uy, ux) - math.pi / 2 + math.pi * i / 6 for i in range(7))]
                    path = self.outline(capsule, clockwise=True)
                    if path:
                        paths.append(path)
        return paths

    def positions(self, point: tuple[float, float], reach: float) -> Ring:
        """Every place on screen where a point of the map shows, up to the margin around the frame."""
        x, y = self.flat(point)
        spots = (self.turned(x + offset, y) for offset in self.copies(x - reach, x + reach))
        return [(x, y) for x, y in spots if -MARGIN < x < self.width + MARGIN and -MARGIN < y < self.height + MARGIN]


class MapArt:
    """The visible content of a map scene, ready to be drawn from any camera position."""

    def __init__(self, scene: GeoScene):
        hidden_types = {layer.layer_type for layer in scene.layers if not layer.visible}
        hidden_layers = {layer.id for layer in scene.layers if not layer.visible}
        self.home = View(*unit(scene.center_lon, scene.center_lat), scene.zoom)
        self.world = _world_units() if "base" not in hidden_types else []
        self.regions = [
            (_polygon_units(region.geojson), {"fill": region.fill_color, "opacity": region.fill_opacity, "stroke": region.stroke_color}, region.stroke_width)
            for region in scene.regions if region.visible
        ] if "regions" not in hidden_types else []
        self.routes = [
            ([unit(point[0], point[1]) for point in route.points], route.width, route.line_style, route.color)
            for route in scene.routes if len(route.points or []) >= 2 and route.width > 0
        ] if "routes" not in hidden_types else []
        self.markers = [
            (unit(marker.longitude, marker.latitude), marker.size, marker.color, ass_text(marker.label) if "labels" not in hidden_types and marker.label else "")
            for marker in scene.markers if marker.visible and marker.layer_id not in hidden_layers
        ] if "markers" not in hidden_types else []

    def header(self, width: int, height: int) -> str:
        scale = max(width, height) / REFERENCE_WIDTH
        return _HEADER.format(width=width, height=height, styles="\n".join((
            _style("Shape", 20),
            _style("Label", 20 * scale, colour="#f2f0e8", outline_colour="#10130f", outline=1.6 * scale, align=4, bold=True),
        )))

    def events(self, view: View, width: int, height: int, start: str = "0:00:00.00", end: str = "9:59:59.00") -> str:
        project = _Projection(view, width, height)
        scale = project.scale
        time = {"start": start, "end": end}
        out = [_event(f"{{\\an7\\pos(0,0)\\bord0\\1c{ass_colour('#15201f')}\\p1}}m 0 0 l {width} 0 {width} {height} 0 {height}{{\\p0}}", **time)]
        for polygons in self.world:
            out.append(_shape(project.polygon_paths(polygons), fill="#253532", stroke="#546d69", stroke_width=0.65 * scale, layer=1, **time))
        for polygons, look, stroke_width in self.regions:
            out.append(_shape(project.polygon_paths(polygons), **look, stroke_width=stroke_width * scale / 2, layer=2, **time))
        for points, line_width, line_style, colour in self.routes:
            out.append(_shape(project.line_paths(points, line_width * scale * 1.3, line_style), fill=colour, layer=3, **time))
        for point, size, colour, label in self.markers:
            radius = max(3, size * 0.7) * scale
            for x, y in project.positions(point, radius):
                circle = [(x + radius * math.cos(i * math.pi / 16), y + radius * math.sin(i * math.pi / 16)) for i in range(32)]
                out.append(_shape([_path(_clip(circle, (-MARGIN, -MARGIN), (width + MARGIN, height + MARGIN)))], fill=colour, stroke="#f2f0e8", stroke_width=1.2 * scale, layer=4, **time))
                if label:
                    out.append(_event(f"{{\\an4\\pos({x + radius + 7 * scale:.1f},{y:.1f})\\q2}}{label}", layer=5, style="Label", **time))
        return "".join(out)


def region_points(geojson: dict) -> list[tuple[float, float]]:
    return [point for polygon in _polygon_units(geojson) for point in polygon.rings[0]]


def map_ass(scene: GeoScene, width: int, height: int) -> str:
    art = MapArt(scene)
    return art.header(width, height) + art.events(art.home, width, height)


# ── Title cards ───────────────────────────────────────────────────────────────

def card_ass(scene: StoryboardScene, width: int, height: int) -> str:
    unit = min(width, height) / 720
    margin = round(width * 0.09)
    description = " ".join((scene.description or "").split())
    if len(description) > 320:
        description = description[:319].rstrip() + "…"
    out = [_HEADER.format(width=width, height=height, styles="\n".join((
        _style("Shape", 20),
        _style("Title", 58 * unit, colour="#f1f0eb", align=1, margins=(margin, margin, round(height * 0.5)), bold=True),
        _style("Body", 27 * unit, colour="#a9aaa2", align=7, margins=(margin, margin, round(height * 0.5 + 30 * unit))),
        _style("Number", 20 * unit, colour="#c4a568", align=7, margins=(margin, margin, round(height * 0.12)), bold=True),
    )))]
    out.append(_event(f"{{\\an7\\pos(0,0)\\bord0\\1c{ass_colour('#141513')}\\p1}}m 0 0 l {width} 0 {width} {height} 0 {height}{{\\p0}}"))
    rule_y, rule_h = round(height * 0.5 + 10 * unit), max(2, round(3 * unit))
    out.append(_event(f"{{\\an7\\pos({margin},{rule_y})\\bord0\\1c{ass_colour('#c4a568')}\\p1}}m 0 0 l {round(90 * unit)} 0 {round(90 * unit)} {rule_h} 0 {rule_h}{{\\p0}}"))
    out.append(_event(str(scene.scene_number), layer=1, style="Number"))
    out.append(_event(ass_text(scene.title), layer=1, style="Title"))
    if description:
        out.append(_event(ass_text(description), layer=1, style="Body"))
    return "".join(out)


# ── Subtitles ─────────────────────────────────────────────────────────────────

def subtitles_ass(cues: list[tuple[float, float, str]], style: dict, width: int, height: int) -> str:
    """Cues are (start_ms, end_ms, text) relative to the rendered file. Font size is relative to 1080 lines."""
    unit = min(width, height) / 1080
    size = style["font_size"] * unit
    align = {"bottom": 2, "middle": 5, "top": 8}[style["position"]]
    boxed = style["background"] == "box"
    line = _style(
        "Subtitle", size, colour=style["color"], outline_colour=style["background_color"],
        outline=size * 0.22 if boxed else size * 0.07 if style["background"] == "outline" else 0,
        border=3 if boxed else 1, align=align, margins=(round(width * 0.08), round(width * 0.08), round(height * 0.06)),
    )
    events = "".join(_event(ass_text(text), style="Subtitle", start=ass_time(start), end=ass_time(end)) for start, end, text in cues if end > start)
    return _HEADER.format(width=width, height=height, styles=line) + events


# ── Stills ────────────────────────────────────────────────────────────────────

def render_still(ass: str, width: int, height: int, *, transparent: bool = False) -> Path:
    """Rasterise a drawing once and reuse it while its content stays the same."""
    if not transparent:
        return cached_still(f"{width}x{height}\n{ass}", ass, [f"color=c=black:s={width}x{height}:r=1", "-vf", "format=rgb24,ass=filename=still.ass"])
    # FFmpeg's own transparent drawing misjudges half-transparent colours. Drawing on black and on white
    # instead shows exactly how much of the background each pixel lets through.
    dark, light = (f"color=c={colour}:s={width}x{height}:r=1,format=gbrp,ass=filename=still.ass" for colour in ("black", "white"))
    return cached_still(f"transparent {width}x{height}\n{ass}", ass, [
        f"{dark},split[dark][picture];{light}[light];[light][dark]blend=all_mode=subtract,negate,split[cover][plane];"
        "[plane]extractplanes=g[alpha];[picture][cover]blend=all_mode=divide[colour];[colour][alpha]alphamerge,format=rgba",
    ])


def noise_still(width: int, height: int) -> Path:
    """Evenly distributed grain for dissolves, coarse enough to survive video compression."""
    source = f"color=c=black:s={max(2, width // 4)}x{max(2, height // 4)}:r=1,format=gray,geq=lum='random(1)*255.99'"
    return cached_still(f"noise {width}x{height}", "", [source])


def cached_still(key: str, ass: str, source: list[str]) -> Path:
    folder = settings.resolved_media_dir() / "cache" / "stills"
    target = folder / f"{hashlib.sha256(key.encode()).hexdigest()}.png"
    if target.exists():
        target.touch()
        return target
    work = folder / f"tmp-{uuid.uuid4().hex}"
    work.mkdir(parents=True)
    try:
        (work / "still.ass").write_text(ass, encoding="utf-8")
        with _still_slots:
            result = run_tool("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", *source, "-frames:v", "1", "-update", "1", "still.png"], timeout=120, cwd=work)
        if result.returncode or not (work / "still.png").exists():
            raise MediaError("still_failed", "FFmpeg could not draw this map or title.", 500)
        (work / "still.png").replace(target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for old in sorted(folder.glob("*.png"), key=lambda path: path.stat().st_mtime, reverse=True)[MAX_CACHED_STILLS:]:
        old.unlink(missing_ok=True)
    return target
