"""Pictures of maps for stills and for the video: animated cameras and photos pinned to a place.

An animated map is drawn frame by frame into a lossless intermediate file, which the renderer then uses
like any other clip. Every frame is computed from its own time, so the same project always gives the same video.
"""
import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.models import GeoScene, MediaAsset
from app.services import camera as cameras, graphics
from app.services.camera import View, unit
from app.services.media import IMAGE_DEMUXERS, SAFE_INPUT, asset_path, is_available

FRAMES_PER_PART = 90  # Keeps each drawing script to a few megabytes.
CLOCK = 25  # Drawing scripts are timed in hundredths of a second, so a clock of exactly 4 per frame is used and retimed afterwards.
PARTS_AT_ONCE = max(1, min(4, (os.cpu_count() or 2) // 2))  # FFmpeg draws one map on a single core.
PIN_GAP = 14  # Between a picture and its place, in reference pixels.


@dataclass(frozen=True)
class Picture:
    path: Path
    demuxer: str
    point: tuple[float, float]
    width: float  # Percent of the frame's width.
    opacity: float
    ratio: float  # Height divided by width.


@dataclass(frozen=True)
class Shot:
    """A map as it appears in one clip."""

    art: graphics.MapArt
    camera: dict | None
    pictures: list[Picture]
    begins_ms: int = 0  # Where in the camera move the clip starts.

    @property
    def moves(self) -> bool:
        return cameras.moves(self.camera)

    def view(self, ms: float) -> View:
        return cameras.view_at(self.camera["keyframes"], self.begins_ms + ms) if self.camera else self.art.home


def shot(scene: GeoScene, assets: dict[int, MediaAsset], begins_ms: int = 0) -> Shot:
    pictures = []
    for row in scene.overlays or []:
        asset = assets.get(row["asset_id"])
        if asset is not None and asset.kind == "image" and row.get("visible", True) and is_available(asset):
            pictures.append(Picture(asset_path(asset), IMAGE_DEMUXERS[asset.details["video_codec"]], unit(row["lon"], row["lat"]), row["width"], row["opacity"], asset.height / asset.width))
    return Shot(graphics.MapArt(scene), scene.camera, pictures, begins_ms)


def picture_size(picture: Picture, width: int) -> tuple[int, int]:
    wide = max(2, round(width * picture.width / 200) * 2)
    return wide, max(2, round(wide * picture.ratio / 2) * 2)


def picture_place(picture: Picture, view: View, width: int, height: int) -> tuple[int, int]:
    """Top left corner. The picture stands above its place, on the copy of the world nearest to the centre."""
    project = graphics._Projection(view, width, height)
    x = view.x + (picture.point[0] - view.x + 0.5) % 1 - 0.5
    x, y = project.turned(*project.flat((x, picture.point[1])))
    wide, tall = picture_size(picture, width)
    return round(x - wide / 2), round(y - tall - PIN_GAP * project.scale)


def _by_frame(values: list[int]) -> str:
    """An FFmpeg expression that returns values[n], as a balanced tree of comparisons."""
    runs = [(index, value) for index, value in enumerate(values) if index == 0 or value != values[index - 1]]

    def tree(rows: list[tuple[int, int]]) -> str:
        if len(rows) == 1:
            return str(rows[0][1])
        half = len(rows) // 2
        return f"if(lt(n,{rows[half][0]}),{tree(rows[:half])},{tree(rows[half:])})"

    return tree(runs)


def _graph(pictures: list[Picture], views: list[View], width: int, height: int, source: str) -> str:
    graph = [f"{source}[map0]"]
    for index, picture in enumerate(pictures):
        wide, tall = picture_size(picture, width)
        places = [picture_place(picture, view, width, height) for view in views]
        graph.append(f"[{index}:v:0]scale={wide}:{tall}:flags=lanczos,format=rgba,colorchannelmixer=aa={picture.opacity:.4f},loop=loop=-1:size=1:start=0,settb=1/{CLOCK},setpts=N[pin{index}]")
        graph.append(f"[map{index}][pin{index}]overlay=x='{_by_frame([x for x, _ in places])}':y='{_by_frame([y for _, y in places])}':eval=frame:format=rgb:eof_action=pass[map{index + 1}]")
    return ";\n".join(graph) + f";\n[map{len(pictures)}]"


def _picture_inputs(pictures: list[Picture]) -> list[str]:
    return [part for picture in pictures for part in ("-f", picture.demuxer, *SAFE_INPUT, "-i", str(picture.path))]


def still(shot: Shot, width: int, height: int, ms: float = 0) -> Path:
    view = shot.view(ms)
    drawing = shot.art.header(width, height) + shot.art.events(view, width, height)
    if not shot.pictures:
        return graphics.render_still(drawing, width, height)
    key = hashlib.sha256(repr((width, height, drawing, [(picture.path.name, picture.path.stat().st_size, picture.point, picture.width, picture.opacity) for picture in shot.pictures])).encode()).hexdigest()
    source = f"color=c=black:s={width}x{height}:r={CLOCK},format=rgb24,ass=filename=still.ass"
    return graphics.cached_still(f"map {key}", drawing, [*_picture_inputs(shot.pictures), "-filter_complex", _graph(shot.pictures, [view], width, height, source) + "null"])


def sequence(shot: Shot, first: int, last: int, fps: int, width: int, height: int, work: Path, name: str, run: Callable[[list[str], int, int, int], None]) -> Path:
    """Draw frames `first` up to `last` of a clip.

    `run` executes FFmpeg and receives the frames done before and after, and the length of its longest output.
    """
    parts = [(begin, min(last, begin + FRAMES_PER_PART)) for begin in range(first, last, FRAMES_PER_PART)]
    inputs = _picture_inputs(shot.pictures)
    for start in range(0, len(parts), PARTS_AT_ONCE):
        batch = parts[start:start + PARTS_AT_ONCE]
        graphs, outputs = [], []
        for number, (begin, end) in enumerate(batch, start):
            part = f"{name}-{number}"
            _write_part(shot, begin, end, fps, width, height, work, part)
            graphs += ["-/filter_complex", f"{part}.txt"]
            outputs += ["-map", f"[{part}]", "-frames:v", str(end - begin), "-r", str(fps), "-c:v", "ffv1", "-level", "3", "-g", "1", "-pix_fmt", "bgr0", "-video_track_timescale", "90000", f"{part}.mov"]
        run([*inputs, *graphs, *outputs], batch[0][0] - first, batch[-1][1] - first, max(end - begin for begin, end in batch))
    if len(parts) == 1:
        return work / f"{name}-0.mov"
    (work / f"{name}-parts.txt").write_text("".join(f"file {name}-{number}.mov\n" for number in range(len(parts))), encoding="ascii")
    run(["-f", "concat", "-i", f"{name}-parts.txt", "-c", "copy", "-video_track_timescale", "90000", f"{name}.mov"], last - first, last - first, last - first)
    for number in range(len(parts)):
        (work / f"{name}-{number}.mov").unlink()
    return work / f"{name}.mov"


def _write_part(shot: Shot, begin: int, end: int, fps: int, width: int, height: int, work: Path, part: str) -> None:
    """The drawing script and filter graph for one run of frames."""
    views = [shot.view(frame * 1000 / fps) for frame in range(begin, end)]
    script, index = [shot.art.header(width, height)], 0
    while index < len(views):
        until = index + 1
        while until < len(views) and views[until] == views[index]:
            until += 1  # A camera that stands still is drawn once.
        script.append(shot.art.events(views[index], width, height, graphics.ass_time(index * 1000 / CLOCK), graphics.ass_time(until * 1000 / CLOCK)))
        index = until
    (work / f"{part}.ass").write_text("".join(script), encoding="utf-8")
    # Half a frame of offset keeps each frame well inside its own drawing.
    source = f"color=c=black:s={width}x{height}:r={CLOCK},setpts=PTS+0.02/TB,format=rgb24,ass=filename={part}.ass,settb=1/{CLOCK},setpts=N"
    (work / f"{part}.txt").write_text(_graph(shot.pictures, views, width, height, source) + f"settb=1/{fps},setpts=N[{part}]", encoding="utf-8")
