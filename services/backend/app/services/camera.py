"""Animated map cameras: where the map is looking at any moment.

The desktop preview (features/geo/camera.ts) uses the same formulas. packages/contracts/map-camera.json
holds values that both must produce, which is what keeps the preview and the exported video identical.

Positions use Web Mercator coordinates from 0 to 1. A time is in milliseconds from the start of the move.
"""
import math
from dataclasses import dataclass

REFERENCE = 800  # The long side of the frame, in the pixels that zoom levels are defined for.
TILE = 256
CURVE = 1.42  # How far a flight pulls back; the value recommended by van Wijk and Nuij.
MAX_LATITUDE = 85.0511
MIN_ZOOM, MAX_ZOOM = 0.0, 18.0


@dataclass(frozen=True)
class View:
    x: float
    y: float
    zoom: float
    bearing: float = 0.0


def unit(lon: float, lat: float) -> tuple[float, float]:
    lat = math.radians(max(-MAX_LATITUDE, min(MAX_LATITUDE, lat)))
    return (lon + 180) / 360, (1 - math.log(math.tan(lat) + 1 / math.cos(lat)) / math.pi) / 2


def lonlat(x: float, y: float) -> tuple[float, float]:
    lon = (x % 1) * 360 - 180
    return lon, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))


def view_of(frame: dict) -> View:
    x, y = unit(frame["lon"], frame["lat"])
    return View(x, y, frame["zoom"], frame.get("bearing", 0.0))


def ease(kind: str, t: float) -> float:
    if kind == "smooth":
        return t * t * (3 - 2 * t)
    if kind == "ease_in":
        return t * t
    if kind == "ease_out":
        return t * (2 - t)
    return t


def _direct(start: View, distance: float, target_zoom: float, t: float) -> tuple[float, float]:
    """Share of the way travelled, and the zoom. Zooming keeps one point of the map still on screen."""
    zoom = start.zoom + (target_zoom - start.zoom) * t
    if abs(target_zoom - start.zoom) < 1e-6:
        return t, zoom
    first, last, now = 2 ** -start.zoom, 2 ** -target_zoom, 2 ** -zoom
    return (first - now) / (first - last), zoom


def _flight(start: View, distance: float, target_zoom: float, t: float) -> tuple[float, float]:
    """The smooth pull back, travel, and approach of van Wijk and Nuij, "Smooth and efficient zooming and panning"."""
    w0, w1 = REFERENCE * 2 ** -start.zoom, REFERENCE * 2 ** -target_zoom
    u1 = distance * TILE
    if u1 < 1e-6 * max(w0, w1):
        return t, start.zoom + (target_zoom - start.zoom) * t
    square = CURVE * CURVE

    def r(w: float, sign: float) -> float:
        b = (w1 * w1 - w0 * w0 + sign * square * square * u1 * u1) / (2 * w * square * u1)
        return -math.asinh(b)

    r0, r1 = r(w0, 1), r(w1, -1)
    s = t * (r1 - r0) / CURVE
    u = w0 * (math.cosh(r0) * math.tanh(CURVE * s + r0) - math.sinh(r0)) / square
    w = w0 * math.cosh(r0) / math.cosh(CURVE * s + r0)
    return u / u1, math.log2(REFERENCE / w)


def between(start: View, end: View, path: str, t: float) -> View:
    if t <= 0:
        return start
    if t >= 1:
        return end
    # The short way around the globe and around the compass.
    dx = (end.x - start.x + 0.5) % 1 - 0.5
    dy = end.y - start.y
    turn = (end.bearing - start.bearing + 180) % 360 - 180
    share, zoom = (_flight if path == "fly" else _direct)(start, math.hypot(dx, dy), end.zoom, t)
    return View(start.x + dx * share, start.y + dy * share, zoom, start.bearing + turn * t)


def view_at(keyframes: list[dict], ms: float) -> View:
    """The camera at a moment. Before the first and after the last keyframe it stands still."""
    if ms <= keyframes[0]["time_ms"]:
        return view_of(keyframes[0])
    for start, end in zip(keyframes, keyframes[1:]):
        if ms < end["time_ms"]:
            t = (ms - start["time_ms"]) / (end["time_ms"] - start["time_ms"])
            return between(view_of(start), view_of(end), end.get("path", "direct"), ease(end.get("easing", "smooth"), t))
    return view_of(keyframes[-1])


def duration_ms(camera: dict | None) -> int:
    return camera["keyframes"][-1]["time_ms"] if camera else 0


def moves(camera: dict | None) -> bool:
    if not camera:
        return False
    first = view_of(camera["keyframes"][0])
    return any(view_of(frame) != first for frame in camera["keyframes"][1:])


# ── Presets ───────────────────────────────────────────────────────────────────

class PresetError(ValueError):
    """The scene lacks something that the preset follows."""


PRESETS = (
    {"id": "global_overview", "name": "Global Overview", "description": "A slow drift across the whole world.", "needs": None, "duration_ms": 10_000},
    {"id": "country_focus", "name": "Country Focus", "description": "Approach one country from its wider region, then hold.", "needs": "country", "duration_ms": 7_000},
    {"id": "regional_focus", "name": "Regional Focus", "description": "Settle on everything drawn on this map, with a slow push in.", "needs": "content", "duration_ms": 7_000},
    {"id": "city_focus", "name": "City Focus", "description": "Fly down to one marker.", "needs": "marker", "duration_ms": 6_000},
    {"id": "border_transition", "name": "Border Transition", "description": "Move from one territory to its neighbour, showing both in between.", "needs": "two_regions", "duration_ms": 8_000},
    {"id": "territory_expansion", "name": "Territory Expansion", "description": "Start on the first territory and pull back until all of them are in view.", "needs": "two_regions", "duration_ms": 9_000},
    {"id": "migration_route", "name": "Historical Migration Route", "description": "Travel along a route from its start to its end, then show the whole journey.", "needs": "route", "duration_ms": 14_000},
    {"id": "trade_route", "name": "Trade Route Overview", "description": "Show the whole route, pass along it at a distance, and return to the overview.", "needs": "route", "duration_ms": 14_000},
    {"id": "movement_overview", "name": "Geographic Movement Overview", "description": "Fly from marker to marker in order, then show them all.", "needs": "two_markers", "duration_ms": 15_000},
)

Points = list[tuple[float, float]]


def _unwrapped(points: Points) -> Points:
    """Move points across the date line so that neighbours stay neighbours."""
    if not points:
        return []
    origin = points[0][0]
    return [(origin + (x - origin + 0.5) % 1 - 0.5, y) for x, y in points]


def fit(points: Points, frame: tuple[float, float], fill: float = 0.75, closest: float = 7.0) -> View:
    """The view that shows all points, using at most `fill` of the frame."""
    points = _unwrapped(points)
    left, right = min(x for x, _ in points), max(x for x, _ in points)
    top, bottom = min(y for _, y in points), max(y for _, y in points)
    room = min(frame[0] * fill / max(1e-9, (right - left) * TILE), frame[1] * fill / max(1e-9, (bottom - top) * TILE))
    return View((left + right) / 2, (top + bottom) / 2, max(1.0, min(closest, math.log2(room))))


def _keyframe(view: View, share: float, duration: int, easing: str = "smooth", path: str = "direct", bearing: float = 0.0) -> dict:
    lon, lat = lonlat(view.x, view.y)
    return {"time_ms": round(share * duration), "lat": round(lat, 5), "lon": round(lon, 5), "zoom": round(max(MIN_ZOOM, min(MAX_ZOOM, view.zoom)), 3), "bearing": bearing, "easing": easing, "path": path}


def _closer(view: View, zoom: float) -> View:
    return View(view.x, view.y, max(1.0, view.zoom + zoom), view.bearing)


def _along(points: Points, count: int) -> Points:
    """Evenly spaced points along a line."""
    points = _unwrapped(points)
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    total = sum(lengths)
    if not total:
        return [points[0]] * count
    result = []
    for index in range(count):
        left = total * index / (count - 1)
        for (a, b), length in zip(zip(points, points[1:]), lengths):
            if left <= length or b is points[-1]:
                share = min(1, left / length) if length else 0
                result.append((a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share))
                break
            left -= length
    return result


def build_preset(preset_id: str, *, frame: tuple[float, float], duration: int, regions: list[Points], routes: list[Points], markers: Points, country: Points | None) -> list[dict]:
    """Keyframes for a built-in preset, fitted to what is on the map. `frame` is the picture shape."""
    size = tuple(REFERENCE * side / max(frame) for side in frame)
    everything = [point for group in (*regions, *routes) for point in group] + markers

    def key(view: View, share: float, **options) -> dict:
        return _keyframe(view, share, duration, **options)

    if preset_id == "global_overview":
        middle = fit(everything, size).x if everything else 0.5
        zoom = max(1.0, math.log2(max(size) / TILE))
        return [key(View(middle - 0.08, 0.42, zoom), 0), key(View(middle + 0.08, 0.42, zoom + 0.15), 1, easing="linear")]
    if preset_id == "country_focus":
        if not country:
            raise PresetError("Choose a country for this preset.")
        view = fit(country, size)
        return [key(_closer(view, -2.2), 0), key(view, 0.75), key(_closer(view, 0.12), 1, easing="linear")]
    if preset_id == "regional_focus":
        if not everything:
            raise PresetError("Add a marker, route, or region to this map first.")
        view = fit(everything, size)
        return [key(_closer(view, -1.2), 0), key(view, 0.6), key(_closer(view, 0.2), 1, easing="linear")]
    if preset_id == "city_focus":
        if not markers:
            raise PresetError("Add a marker for the city first.")
        city = View(*markers[0], 7.0)
        return [key(_closer(city, -3.5), 0), key(city, 0.8, path="fly"), key(_closer(city, 0.15), 1, easing="linear")]
    if preset_id == "border_transition":
        if len(regions) < 2:
            raise PresetError("Add two regions to this map first.")
        first, second = regions[0], regions[1]
        return [key(fit(first, size), 0), key(fit(first, size), 0.12), key(fit(first + second, size, 0.85), 0.5), key(fit(second, size), 0.88), key(fit(second, size), 1)]
    if preset_id == "territory_expansion":
        if len(regions) < 2:
            raise PresetError("Add at least two regions to this map first.")
        steps = [regions[0]]
        for region in regions[1:]:
            steps.append(steps[-1] + region)
        if len(steps) > 6:
            steps = [steps[round(index * (len(steps) - 1) / 5)] for index in range(6)]
        frames = [key(fit(steps[0], size), 0), key(fit(steps[0], size), 0.1)]
        return frames + [key(fit(step, size), 0.1 + 0.9 * (index + 1) / (len(steps) - 1)) for index, step in enumerate(steps[1:])]
    if preset_id in ("migration_route", "trade_route"):
        if not routes:
            raise PresetError("Add a route to this map first.")
        route = routes[0]
        whole = fit(route, size)
        if preset_id == "migration_route":
            near = min(7.0, whole.zoom + 1.8)
            stops = _along(route, 6)
            frames = [key(View(*stop, near), 0.78 * index / 5, easing="ease_in" if index == 1 else "ease_out" if index == 5 else "linear") for index, stop in enumerate(stops)]
            return [*frames, key(whole, 0.95), key(whole, 1)]
        near = min(7.0, whole.zoom + 1.0)
        early, middle, late = (View(*stop, near) for stop in _along(route, 5)[1:4])
        return [key(whole, 0), key(whole, 0.12), key(early, 0.32), key(middle, 0.5, easing="linear"), key(late, 0.68, easing="linear"), key(whole, 0.9), key(whole, 1)]
    if preset_id == "movement_overview":
        if len(markers) < 2:
            raise PresetError("Add at least two markers to this map first.")
        stops = markers if len(markers) <= 7 else [markers[round(index * (len(markers) - 1) / 6)] for index in range(7)]
        whole = fit(stops, size, 0.7)
        near = min(6.0, whole.zoom + 1.6)
        step = 0.82 / len(stops)
        frames = []
        for index, stop in enumerate(stops):
            view = View(*stop, near)
            frames += [key(view, index * step, path="fly"), key(view, index * step + step * 0.35)]
        return [*frames, key(whole, 0.95, path="fly"), key(whole, 1)]
    raise PresetError("This camera preset does not exist.")


def recentre(keyframes: list[dict], lat: float, lon: float) -> list[dict]:
    """Move a saved camera so that it ends at another place."""
    end, target = view_of(keyframes[-1]), unit(lon, lat)
    result = []
    for frame in keyframes:
        view = view_of(frame)
        moved = lonlat(view.x + target[0] - end.x, min(1, max(0, view.y + target[1] - end.y)))
        result.append({**frame, "lon": round(moved[0], 5), "lat": round(moved[1], 5)})
    return result
