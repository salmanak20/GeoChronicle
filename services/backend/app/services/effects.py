"""Clip effects as FFmpeg filters: colour, placement, zoom and pan, dissolves, and ducking.

The editor's live preview applies the same formulas in `effects.ts`. Both sides are tested against
`packages/contracts/clip-effects.json`, so change them together.
"""
from functools import lru_cache

from app.schemas.production import Effects, Placement

LUT_SIZE = 33
MOTION_MARGIN = 2  # Transparent pixels around a moving picture, so its edge is never smeared outwards.
MAX_SUPERSAMPLE = 2.0
DISSOLVE_SOFTNESS = 4  # Higher values give each grain a harder edge.
DUCK_LEVEL = 0.25  # About -12 dB.
DUCK_RAMP = 0.35  # Seconds.

Matrix = tuple[tuple[float, float, float, float], ...]
_IDENTITY: Matrix = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0))


# ── Colour ────────────────────────────────────────────────────────────────────

def _after(second: Matrix, first: Matrix) -> Matrix:
    """The matrix that applies `first` and then `second`. The fourth column is a constant."""
    return tuple(tuple(sum(row[k] * first[k][column] for k in range(3)) + (row[3] if column == 3 else 0) for column in range(4)) for row in second)


def _gains(red: float, green: float, blue: float) -> Matrix:
    return ((red, 0, 0, 0), (0, green, 0, 0), (0, 0, blue, 0))


def _saturation(amount: float) -> Matrix:
    luma = (0.2126, 0.7152, 0.0722)
    return tuple(tuple((1 - amount) * luma[column] + (amount if row == column else 0) for column in range(3)) + (0,) for row in range(3))


def _contrast(amount: float) -> Matrix:
    offset = 0.5 - 0.5 * amount
    return ((amount, 0, 0, offset), (0, amount, 0, offset), (0, 0, amount, offset))


_LOOKS: dict[str, tuple[Matrix, ...]] = {
    "none": (),
    "warm": (_gains(1.08, 1.01, 0.9), _contrast(1.05)),
    "cool": (_saturation(0.85), _gains(0.92, 1.0, 1.1), _contrast(1.05)),
    "faded": (_saturation(0.55), _gains(1.04, 1.0, 0.92), _contrast(0.8)),
    "sepia": (((0.393, 0.769, 0.189, 0), (0.349, 0.686, 0.168, 0), (0.272, 0.534, 0.131, 0)), _contrast(0.92)),
    "monochrome": (_saturation(0), _contrast(1.08)),
}


def colour_matrix(effects: Effects) -> Matrix | None:
    """Every colour control as one RGB matrix, or None when nothing changes."""
    steps: list[Matrix] = []
    if effects.temperature:
        shift = effects.temperature / 100 * 0.2
        steps.append(_gains(1 + shift, 1, 1 - shift))
    if effects.saturation:
        steps.append(_saturation(1 + effects.saturation / 100))
    steps += _LOOKS[effects.look]
    if effects.contrast:
        steps.append(_contrast(1 + effects.contrast / 100))
    if effects.brightness:
        lift = effects.brightness / 200
        steps.append(((1, 0, 0, lift), (0, 1, 0, lift), (0, 0, 1, lift)))
    if not steps:
        return None
    result = _IDENTITY
    for step in steps:
        result = _after(step, result)
    return result


@lru_cache(maxsize=32)
def cube(matrix: Matrix) -> str:
    """The matrix as a .cube lookup table, FFmpeg's fastest way to apply it with correct clipping."""
    levels = [index / (LUT_SIZE - 1) for index in range(LUT_SIZE)]
    lines = [f"LUT_3D_SIZE {LUT_SIZE}"]
    for blue in levels:
        for green in levels:
            for red in levels:
                lines.append(" ".join(f"{min(1.0, max(0.0, row[0] * red + row[1] * green + row[2] * blue + row[3])):.5f}" for row in matrix))
    return "\n".join(lines) + "\n"


# ── Placement and motion ──────────────────────────────────────────────────────

def even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def is_moving(effects: Effects) -> bool:
    return effects.move_to is not None and effects.move_to != effects.placement


def supersample(effects: Effects) -> float:
    """How much larger than the frame a picture is prepared, so that zooming in stays sharp."""
    largest = max(effects.placement.scale, effects.move_to.scale if effects.move_to else 0)
    return min(MAX_SUPERSAMPLE, max(1.0, largest))


def overlay_position(placement: Placement, width: int, height: int) -> str:
    """Overlay coordinates for a still-standing picture that `visible_crop` may already have cut."""
    x, y = round(width * placement.x / 100), round(height * placement.y / 100)
    if placement.scale <= 1:
        return f"x=(W-w)/2{x:+d}:y=(H-h)/2{y:+d}"
    # A picture lying completely outside the frame is cut to two pixels and then moved out of sight.
    return f"x='if(lte(w,2),W,clip((W-w)/2{x:+d},0,W-w))':y='if(lte(h,2),H,clip((H-h)/2{y:+d},0,H-h))'"


def visible_crop(placement: Placement, width: int, height: int) -> str:
    """Drop the parts of an enlarged picture that fall outside the frame, which keeps memory use low."""
    parts = []
    for size, frame, offset in (("iw", width, round(width * placement.x / 100)), ("ih", height, round(height * placement.y / 100))):
        left = f"(({size}-{frame})/2{-offset:+d})"
        parts.append((f"max(2,min({size},{left}+{frame})-max(0,{left}))", f"min({size}-2,max(0,{left}))"))
    (w, x), (h, y) = parts
    return f"crop=w='{w}':h='{h}':x='{x}':y='{y}'"


def motion_filters(effects: Effects, width: int, height: int, factor: float, offset: int, length: int) -> list[str]:
    """Zoom and pan with sub-pixel sampling, because whole-pixel scaling visibly shakes at documentary speeds.

    The input is a picture of the frame's shape, `factor` times its size, with a transparent margin.
    """
    start, end = effects.placement, effects.move_to or effects.placement
    canvas = even(width * factor), even(height * factor)
    ease = "st(0,ld(0)*ld(0)*(3-2*ld(0)))*0+" if effects.easing == "smooth" else ""
    # `on` counts output frames from 1; the offset continues a move that began in an earlier chunk.
    progress = f"st(0,clip((on-1+{offset})/{length},0,1))*0+{ease}"

    def corner(size: str, pixels: int, first: float, last: float, far: bool) -> str:
        scale = f"({start.scale}+{end.scale - start.scale:.6f}*ld(0))"
        shift = f"({pixels * first / 100:.4f}+{pixels * (last - first) / 100:.4f}*ld(0))"
        return f"'{progress}{size}/2{'+' if far else '-'}({size}/2{'-' if far else '+'}{shift})/{scale}'"

    left, right = (corner("W", canvas[0], start.x, end.x, far) for far in (False, True))
    top, bottom = (corner("H", canvas[1], start.y, end.y, far) for far in (False, True))
    filters = [
        f"perspective=x0={left}:y0={top}:x1={right}:y1={top}:x2={left}:y2={bottom}:x3={right}:y3={bottom}:interpolation=linear:sense=source:eval=frame",
        f"crop={canvas[0]}:{canvas[1]}:{MOTION_MARGIN}:{MOTION_MARGIN}",
    ]
    if canvas != (width, height):
        filters.append(f"scale={width}:{height}")
    return filters


# ── Dissolve ──────────────────────────────────────────────────────────────────

def dissolve_graph(picture: str, noise: str, *, width: int, height: int, fps: int, offset: int, count: int, opening: int) -> list[str]:
    """Reveal a clip grain by grain: a noise picture is brightened until every grain has passed the threshold.

    The result is two streams, `<picture>colour` and `<picture>mask`, for `alphamerge` to join.
    """
    span = 1 + 1 / DISSOLVE_SOFTNESS
    return [
        f"[{noise}]format=gray,loop=loop=-1:size=1:start=0,settb=1/{fps},setpts=N+{offset},trim=end_pts={offset + count},"
        f"eq=brightness='{-span / 2:.6f}+{span:.6f}*min(1,t*{fps}/{opening})':eval=frame,eq=contrast={DISSOLVE_SOFTNESS},scale={width}:{height}:flags=neighbor,format=gray[{picture}grain]",
        f"[{picture}]split[{picture}colour][{picture}copy]",
        f"[{picture}copy]alphaextract[{picture}alpha]",
        f"[{picture}alpha][{picture}grain]blend=all_mode=multiply:shortest=1,format=gray[{picture}mask]",
    ]


# ── Ducking ───────────────────────────────────────────────────────────────────

def merge_spans(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Join speech that is close together, so music does not rise for a moment between sentences."""
    merged: list[tuple[float, float]] = []
    for start, end in sorted(spans):
        if merged and start - merged[-1][1] < 2 * DUCK_RAMP:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def duck_level(time: float, spans: list[tuple[float, float]]) -> float:
    """The music level at a moment. `duck_filter` evaluates the same formula inside FFmpeg."""
    depth = sum(min(1, max(0, min((time - start) / DUCK_RAMP + 1, (end - time) / DUCK_RAMP + 1))) for start, end in spans)
    return 1 - (1 - DUCK_LEVEL) * depth


def duck_filter(spans: list[tuple[float, float]], clip_start: float) -> str:
    terms = "+".join(f"clip(min((t-{start - clip_start:.4f})/{DUCK_RAMP}+1,({end - clip_start:.4f}-t)/{DUCK_RAMP}+1),0,1)" for start, end in spans)
    return f"asetnsamples=n=512:p=0,volume=volume='1-{1 - DUCK_LEVEL}*({terms})':eval=frame"
