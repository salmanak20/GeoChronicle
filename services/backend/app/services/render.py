"""The FFmpeg rendering pipeline.

A timeline is validated and frozen into a plan, its pictures are rendered in chunks with a bounded
number of open inputs, and the chunks are joined while the audio is mixed in one pass. FFmpeg is always
started with an argument list; user text only ever reaches it inside escaped subtitle files.
"""
import hashlib
import json
import logging
import math
import shutil
import subprocess
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.db import session as db_session
from app.models import GeoScene, Project, ProductionTimeline, RenderJob, TimelineClip
from app.schemas.production import Effects, ExportSettings, Placement, RenderRequest, SubtitleStyle, TextStyle
from app.services import effects as fx, graphics, map_render, titles
from app.services.media import (
    IMAGE_DEMUXERS, SAFE_INPUT, MediaError, asset_path, bind_to_backend_lifetime, find_tool, renders_dir, require_engine, require_free_space, run_tool,
)
from app.services.timeline import Sources, find_issues, load_sources, load_tracks

logger = logging.getLogger("geochronicle.render")

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:3": (4, 3)}
QUALITY = {"draft": ("veryfast", "28"), "standard": ("veryfast", "21"), "high": ("medium", "18"), "preview": ("ultrafast", "26")}
SAMPLE_RATE = 48000
MAX_INPUTS_PER_CHUNK = 8
MAX_PREVIEW_MS = 30_000
KEEP_PREVIEWS = 3
STALL_SECONDS = 300
ACTIVE = ("queued", "running")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Rendering must not starve the editor, so FFmpeg runs below normal priority.
_LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


# ── Plan ──────────────────────────────────────────────────────────────────────

@dataclass
class Visual:
    start: int  # Frames on the timeline.
    length: int
    source: Path | None
    demuxer: str | None  # Set for single images.
    still: str | None  # An ASS drawing for maps, title cards, and text.
    source_in: float  # Seconds.
    media_seconds: float | None  # None for pictures that can be held indefinitely.
    fade_in: int
    fade_out: int
    crossfade: int
    tail: int  # Extra frames shown beneath the next clip's crossfade.
    cover: bool
    base: bool  # On the lowest track, so letterbox bars are opaque black.
    effects: Effects = field(default_factory=Effects)
    is_text: bool = False  # Drawn on a transparent frame.
    shot: map_render.Shot | None = None  # A map with a moving camera or pictures.
    drawn_from: int | None = None  # First clip frame in `source`, for a map that was drawn frame by frame.

    @property
    def end(self) -> int:
        return self.start + self.length + self.tail

    @property
    def dissolves(self) -> bool:
        return self.crossfade > 0 and self.effects.transition == "dissolve"

    @property
    def resampled(self) -> bool:
        """Drawn through the motion filters, which always return a whole frame. A dissolve mask needs one too."""
        return fx.is_moving(self.effects) or (self.dissolves and self.effects.placement != Placement())

    def still_size(self, plan: "Plan") -> tuple[int, int]:
        """Drawings that will be enlarged are drawn larger, so they stay sharp."""
        factor = fx.supersample(self.effects)
        return fx.even(plan.width * factor), fx.even(plan.height * factor)


@dataclass
class Sound:
    start: float  # Seconds.
    length: float
    source: Path
    source_in: float
    volume: float
    fade_in: float
    fade_out: float
    duck: list[tuple[float, float]] = field(default_factory=list)  # When speech is heard, in timeline seconds.


@dataclass
class Plan:
    width: int
    height: int
    fps: int
    quality: str
    first: int  # Rendered frame range on the timeline.
    last: int
    visuals: list[Visual] = field(default_factory=list)
    sounds: list[Sound] = field(default_factory=list)
    cues: list[tuple[float, float, str]] = field(default_factory=list)
    subtitle_style: dict = field(default_factory=dict)
    chapters: list[tuple[float, float, str]] = field(default_factory=list)  # Seconds in the rendered file.

    @property
    def frames(self) -> int:
        return self.last - self.first

    @property
    def seconds(self) -> float:
        return self.frames / self.fps


def output_size(aspect_ratio: str, lines: int) -> tuple[int, int]:
    """The short side matches the resolution name, so 1080p portrait is 1080x1920."""
    wide, tall = ASPECTS.get(aspect_ratio, (16, 9))
    scale = lines / min(wide, tall)
    return round(wide * scale / 2) * 2, round(tall * scale / 2) * 2


def build_plan(timeline: ProductionTimeline, request: RenderRequest, db: Session) -> Plan:
    project = db.get(Project, timeline.project_id)
    export = ExportSettings(**timeline.export_settings)
    tracks = load_tracks(timeline, db)
    sources = load_sources(timeline.project_id, [clip for _, clips in tracks for clip in clips], db)
    errors = [issue["message"] for issue in find_issues(tracks, sources) if issue["severity"] == "error"]
    if errors:
        more = f" ({len(errors) - 1} more to fix)" if len(errors) > 1 else ""
        raise MediaError("timeline_not_ready", f"{errors[0]}{more}")

    preview = request.kind == "preview"
    width, height = output_size(project.aspect_ratio, 480 if preview else int(export.resolution[:-1]))
    fps = export.fps
    shown = [(track, clips) for track, clips in tracks if not track.hidden]
    total_ms = max((clip.start_ms + clip.duration_ms for track, clips in shown if not (track.kind == "audio" and track.muted) for clip in clips), default=0)
    first_ms, last_ms = (request.start_ms, min(total_ms, request.end_ms or total_ms, request.start_ms + MAX_PREVIEW_MS)) if preview else (0, total_ms)

    def frame(ms: float) -> int:
        return round(ms * fps / 1000)

    plan = Plan(width, height, fps, "preview" if preview else export.quality, frame(first_ms), frame(last_ms), subtitle_style=SubtitleStyle(**timeline.subtitle_style).model_dump())
    if plan.frames < 1:
        raise MediaError("invalid_range", "There is nothing to render in this part of the timeline.")

    maps = _load_maps(timeline.project_id, sources, db)
    base_track = next((track.uid for track, _ in shown if track.kind == "visual"), None)
    speech: list[tuple[float, float]] = []
    ducked: list[Sound] = []
    for track, clips in shown:
        for index, clip in enumerate(clips):
            following = clips[index + 1] if index + 1 < len(clips) else None
            tail_ms = following.crossfade_ms if track.kind == "visual" and following else 0
            if track.kind == "subtitle":
                plan.cues.append((clip.start_ms, clip.start_ms + clip.duration_ms, clip.text))
            elif track.kind == "visual":
                plan.visuals.append(_visual(clip, tail_ms, track.uid == base_track, sources, maps, plan, frame))
            asset = sources.assets.get(clip.asset_id)
            audible = asset is not None and asset.has_audio and clip.kind in ("asset", "narration")
            if track.kind != "subtitle" and audible and not clip.muted and not track.muted and clip.volume * track.volume > 0:
                # A crossfading video keeps its sound under the next clip only while it has media left.
                spare = max(0, asset.duration_ms - clip.source_in_ms - clip.duration_ms)
                tail_ms = min(tail_ms, spare)
                sound = Sound(
                    clip.start_ms / 1000, (clip.duration_ms + tail_ms) / 1000, asset_path(asset), clip.source_in_ms / 1000, clip.volume * track.volume,
                    (clip.fade_in_ms or clip.crossfade_ms) / 1000, (tail_ms or clip.fade_out_ms) / 1000,
                )
                plan.sounds.append(sound)
                if clip.kind == "narration" or track.role == "narration":
                    speech.append((sound.start, sound.start + sound.length))
                elif track.duck:
                    ducked.append(sound)
    spans = fx.merge_spans(speech)
    for sound in ducked:
        sound.duck = [span for span in spans if span[0] - fx.DUCK_RAMP < sound.start + sound.length and span[1] + fx.DUCK_RAMP > sound.start]
    if not preview:
        plan.chapters = _chapters(timeline, plan.seconds)
    return plan


def _chapters(timeline: ProductionTimeline, seconds: float) -> list[tuple[float, float, str]]:
    marks = [(row["start_ms"] / 1000, row["title"]) for row in sorted(timeline.chapters or [], key=lambda row: row["start_ms"]) if row["start_ms"] / 1000 < seconds]
    if marks and marks[0][0] > 0:
        marks.insert(0, (0.0, timeline.name))  # Players expect the first chapter at the very beginning.
    return [(start, marks[index + 1][0] if index + 1 < len(marks) else seconds, title) for index, (start, title) in enumerate(marks)]


def _load_maps(project_id: int, sources: Sources, db: Session) -> dict[int, GeoScene]:
    wanted = {scene.id for scene in (*sources.geo.values(), *sources.maps_by_scene.values())}
    if not wanted:
        return {}
    statement = select(GeoScene).options(
        selectinload(GeoScene.markers), selectinload(GeoScene.routes), selectinload(GeoScene.regions), selectinload(GeoScene.layers),
    ).where(GeoScene.project_id == project_id, GeoScene.id.in_(wanted)).execution_options(populate_existing=True)
    return {scene.id: scene for scene in db.scalars(statement).all()}


def _visual(clip: TimelineClip, tail_ms: int, base: bool, sources: Sources, maps: dict[int, GeoScene], plan: Plan, frame) -> Visual:
    start, end = frame(clip.start_ms), max(frame(clip.start_ms) + 1, frame(clip.start_ms + clip.duration_ms))
    asset, effects = sources.assets.get(clip.asset_id), Effects(**(clip.effects or {}))
    path = demuxer = still = media_seconds = shot = None
    source_in = 0.0
    if asset is not None:
        path = asset_path(asset)
        if asset.kind == "image":
            demuxer = IMAGE_DEMUXERS[asset.details["video_codec"]]
        else:
            media_seconds = asset.duration_ms / 1000
            source_in = clip.source_in_ms / 1000
    elif clip.kind == "text":
        factor = fx.supersample(effects)
        still = titles.text_ass(clip.text, TextStyle(**(clip.text_style or {})), fx.even(plan.width * factor), fx.even(plan.height * factor))
    else:
        width, height = (fx.even(size * fx.supersample(effects)) for size in (plan.width, plan.height))
        geo = maps.get(clip.geo_scene_id) if clip.kind == "geo_scene" else None
        if clip.kind == "storyboard_scene":
            linked = sources.maps_by_scene.get(clip.storyboard_scene_id)
            geo = maps.get(linked.id) if linked else None
        if geo and (geo.camera or geo.overlays):
            shot = map_render.shot(geo, sources.map_pictures, clip.source_in_ms)
        else:
            still = graphics.map_ass(geo, width, height) if geo else graphics.card_ass(sources.scenes[clip.storyboard_scene_id], width, height)
    return Visual(start, end - start, path, demuxer, still, source_in, media_seconds, frame(clip.fade_in_ms), frame(clip.fade_out_ms), frame(clip.crossfade_ms), frame(tail_ms), clip.fit == "cover", base, effects, clip.kind == "text", shot)


def split_chunks(plan: Plan) -> list[tuple[int, int]]:
    """Cut only where a clip begins or ends and never inside a crossfade."""
    blocked = [(v.start, v.start + v.crossfade) for v in plan.visuals if v.crossfade]
    cuts = sorted({edge for v in plan.visuals for edge in (v.start, v.end) if plan.first < edge < plan.last and not any(low <= edge < high for low, high in blocked)})
    chunks: list[tuple[int, int]] = []
    begin, candidate = plan.first, None
    for edge in [*cuts, plan.last]:
        used = sum(1 for v in plan.visuals if v.start < edge and v.end > begin)
        if used > MAX_INPUTS_PER_CHUNK and candidate is not None:
            chunks.append((begin, candidate))
            begin = candidate
        candidate = edge
    chunks.append((begin, plan.last))
    return chunks


# ── FFmpeg commands ───────────────────────────────────────────────────────────

def _shape_picture(clip: Visual, plan: Plan, files: dict[str, str]) -> tuple[list[str], str]:
    """Filters that fit, grade, and place one picture, and where to lay it over the frame."""
    effects, matrix = clip.effects, fx.colour_matrix(clip.effects)
    factor = fx.supersample(effects) if clip.resampled else effects.placement.scale
    width, height = fx.even(plan.width * factor), fx.even(plan.height * factor)
    fit = f"scale={width}:{height}:force_original_aspect_ratio={'increase' if clip.cover else 'decrease'}:force_divisible_by=2"
    to_video = "out_color_matrix=bt709:out_range=tv"
    if matrix:
        name = f"grade{hashlib.sha256(repr(matrix).encode()).hexdigest()[:12]}.cube"
        files[name] = fx.cube(matrix)
        chain = [fit, "setsar=1", "format=gbrap", f"lut3d=file={name}", f"scale={to_video}", "format=yuva420p"]
    else:
        chain = [f"{fit}:{to_video}", "setsar=1", "format=yuva420p"]
    if clip.cover:
        chain.append(f"crop={width}:{height}")
    elif clip.base and not clip.is_text:
        chain.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    if effects.opacity < 1:
        chain.append(f"lutyuv=a='val*{effects.opacity:.4f}'")
    if clip.resampled:
        margin = fx.MOTION_MARGIN
        chain.append(f"pad={width + 2 * margin}:{height + 2 * margin}:(ow-iw)/2:(oh-ih)/2:color=black@0")
        return chain, "x=0:y=0"
    if clip.dissolves:
        chain.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black@0")
    if factor > 1:
        chain.append(fx.visible_crop(effects.placement, plan.width, plan.height))
    return chain, fx.overlay_position(effects.placement, plan.width, plan.height)


def visual_command(plan: Plan, begin: int, end: int, stills: dict[int, Path], output: str) -> tuple[list[str], dict[str, str]]:
    """Arguments for one chunk, and the graph, subtitle, and colour files they refer to."""
    fps, width, height = plan.fps, plan.width, plan.height
    inputs: list[str] = []
    files: dict[str, str] = {}
    graph = [f"color=c=black:s={width}x{height}:r={fps},trim=end_frame={end - begin},format=yuv420p,setsar=1[base0]"]
    layer = 0
    for index, clip in enumerate(plan.visuals):
        low, high = max(clip.start, begin), min(clip.end, end)
        if low >= high:
            continue
        offset, count, source = low - clip.start, high - low, inputs.count("-i")
        chain: list[str] = []
        if clip.drawn_from is not None:
            # The file holds exactly the frames of this clip. Seeking a quarter frame early lands on the right one.
            position = max(0.0, (offset - clip.drawn_from - 0.25) / fps)
            inputs += ["-ss", f"{position:.6f}", "-t", f"{count / fps + 0.5:.4f}", *SAFE_INPUT, "-i", str(clip.source)]
            chain += [f"fps={fps}:start_time=0"]
            hold = False
        elif clip.media_seconds is None:
            inputs += ["-f", clip.demuxer or "png_pipe", *SAFE_INPUT, "-i", str(clip.source or stills[index])]
            hold = True
        else:
            position = clip.source_in + offset / fps
            hold = position > clip.media_seconds - 0.25
            if hold:
                # Nothing is left to play: hold the final frame.
                inputs += ["-ss", f"{max(0.0, clip.media_seconds - 0.5):.3f}", *SAFE_INPUT, "-i", str(clip.source)]
                chain += ["reverse", "trim=end_frame=1"]
            else:
                inputs += ["-ss", f"{position:.4f}", "-t", f"{count / fps + 0.5:.4f}", *SAFE_INPUT, "-i", str(clip.source)]
                chain += [f"fps={fps}:start_time=0"]
        shaping, place = _shape_picture(clip, plan, files)
        chain += shaping
        chain += ["loop=loop=-1:size=1:start=0"] if hold else ["tpad=stop=-1:stop_mode=clone"]
        chain += [f"settb=1/{fps}", f"setpts=N+{offset}", f"trim=end_pts={offset + count}"]
        if clip.resampled:
            chain += fx.motion_filters(clip.effects, width, height, fx.supersample(clip.effects), offset, clip.length)
        opening = clip.fade_in or clip.crossfade
        head = f"[{source}:v:0]"
        if opening and offset < opening:
            if clip.dissolves:
                noise = inputs.count("-i")
                inputs += ["-f", "png_pipe", *SAFE_INPUT, "-i", str(graphics.noise_still(width, height))]
                graph.append(f"{head}{','.join(chain)}[layer{layer}]")
                graph += fx.dissolve_graph(f"layer{layer}", f"{noise}:v:0", width=width, height=height, fps=fps, offset=offset, count=count, opening=opening)
                head, chain = f"[layer{layer}colour][layer{layer}mask]", ["alphamerge"]
            else:
                chain.append(f"fade=t=in:st=0:d={opening / fps:.6f}:alpha=1")
        if clip.fade_out and offset + count > clip.length - clip.fade_out:
            chain.append(f"fade=t=out:st={(clip.length - clip.fade_out) / fps:.6f}:d={clip.fade_out / fps:.6f}:alpha=1")
        chain.append(f"setpts=PTS{clip.start - begin:+d}")
        graph.append(f"{head}{','.join(chain)}[clip{layer}]")
        graph.append(f"[base{layer}][clip{layer}]overlay={place}:eof_action=pass:repeatlast=0:format=yuv420[base{layer + 1}]")
        layer += 1

    cues = [(start - begin * 1000 / fps, stop - begin * 1000 / fps, text) for start, stop, text in plan.cues if start * fps < end * 1000 and stop * fps > begin * 1000]
    if cues:
        files["subtitles.ass"] = graphics.subtitles_ass(cues, plan.subtitle_style, width, height)
    graph.append(f"[base{layer}]{'ass=filename=subtitles.ass,' if cues else ''}format=yuv420p[video]")
    files["graph.txt"] = ";\n".join(graph)
    preset, crf = QUALITY[plan.quality]
    encode = [
        "-map", "[video]", "-frames:v", str(end - begin), "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", crf, "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-g", str(fps * 2), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "90000", output,
    ]
    return [*inputs, "-/filter_complex", "graph.txt", *encode], files


def audio_graph(plan: Plan, first_input: int) -> tuple[list[str], str]:
    """Inputs and filter graph that place every sound at its sample-accurate position."""
    inputs: list[str] = []
    graph: list[str] = []
    labels: list[str] = []
    window_start, window_end = plan.first / plan.fps, plan.last / plan.fps
    for clip in plan.sounds:
        low, high = max(clip.start, window_start), min(clip.start + clip.length, window_end)
        if high - low < 0.001:
            continue
        offset, length, index = low - clip.start, high - low, len(labels)
        inputs += ["-ss", f"{clip.source_in + offset:.4f}", "-t", f"{length:.4f}", *SAFE_INPUT, "-i", str(clip.source)]
        chain = [f"aresample={SAMPLE_RATE}:async=1:first_pts=0", f"aformat=sample_fmts=fltp:sample_rates={SAMPLE_RATE}:channel_layouts=stereo", f"asetpts=PTS+{offset:.6f}/TB", f"volume={clip.volume:.3f}"]
        if clip.duck:
            chain.append(fx.duck_filter(clip.duck, clip.start))
        if clip.fade_in and offset < clip.fade_in:
            chain.append(f"afade=t=in:st=0:d={clip.fade_in:.6f}")
        if clip.fade_out:
            chain.append(f"afade=t=out:st={clip.length - clip.fade_out:.6f}:d={clip.fade_out:.6f}")
        chain += [f"asetpts=PTS-{offset:.6f}/TB", f"adelay={round((low - window_start) * SAMPLE_RATE)}S:all=1"]
        graph.append(f"[{first_input + index}:a:0]{','.join(chain)}[sound{index}]")
        labels.append(f"[sound{index}]")
    graph.append(f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=0:{plan.seconds:.6f},aformat=sample_fmts=fltp[silence]")
    graph.append(f"[silence]{''.join(labels)}amix=inputs={len(labels) + 1}:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1[audio]")
    return inputs, ";\n".join(graph)


def chapter_file(chapters: list[tuple[float, float, str]]) -> str:
    """FFmpeg's metadata format, with user text escaped."""
    def escape(text: str) -> str:
        # FFmpeg reads a backslash at the end of a line as a continuation even when it is escaped.
        text = " ".join(text.split()).rstrip("\\")
        return "".join(f"\\{ch}" if ch in "=;#\\" else ch for ch in text)
    return ";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(start * 1000)}\nEND={round(end * 1000)}\ntitle={escape(title)}\n" for start, end, title in chapters)


def verify_output(path: Path, plan: Plan) -> dict:
    """Prove the finished file has the expected streams and still decodes at its end."""
    result = run_tool("ffprobe", ["-v", "error", "-count_packets", "-show_format", "-show_streams", "-show_chapters", "-of", "json", str(path)], timeout=300)
    try:
        data = json.loads(result.stdout)
        video = next(s for s in data["streams"] if s["codec_type"] == "video")
        audio = next(s for s in data["streams"] if s["codec_type"] == "audio")
        frames, seconds = int(video["nb_read_packets"]), float(data["format"]["duration"])
    except (ValueError, KeyError, StopIteration) as exc:
        raise MediaError("invalid_output", "The rendered file is incomplete. Try rendering again.", 500) from exc
    expected = video["codec_name"] == "h264" and audio["codec_name"] == "aac" and (video["width"], video["height"]) == (plan.width, plan.height)
    if not expected or frames != plan.frames or abs(seconds - plan.seconds) > 0.25:
        logger.error("Render verification failed: %s frames of %s, %.3fs of %.3fs", frames, plan.frames, seconds, plan.seconds)
        raise MediaError("invalid_output", "The rendered file did not match the timeline. Try rendering again.", 500)
    if len(data.get("chapters", [])) != len(plan.chapters):
        raise MediaError("invalid_output", "The rendered file is missing chapters. Try rendering again.", 500)
    ending = run_tool("ffmpeg", ["-v", "error", "-xerror", "-sseof", "-1", "-i", str(path), "-f", "null", "-"], timeout=120)
    if ending.returncode or ending.stderr.strip():
        raise MediaError("invalid_output", "The rendered file could not be played back. Try rendering again.", 500)
    return {
        "width": video["width"], "height": video["height"], "fps": plan.fps, "frames": frames, "duration_ms": round(seconds * 1000),
        "size_bytes": path.stat().st_size, "video_codec": "h264", "audio_codec": "aac",
        **({"chapters": len(plan.chapters)} if plan.chapters else {}),
    }


# ── Jobs ──────────────────────────────────────────────────────────────────────

class Cancelled(Exception):
    pass


class _Run:
    """One job's process and progress. Shared by the worker and the cancelling request."""

    def __init__(self, job_id: int):
        self.job_id = job_id
        self.lock = threading.Lock()
        self.cancelled = False
        self.process: subprocess.Popen | None = None
        self.last_write = 0.0

    def cancel(self) -> None:
        with self.lock:
            self.cancelled = True
            if self.process and self.process.poll() is None:
                self.process.kill()

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled

    def report(self, stage: str, progress: float, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last_write < 0.5:
            return
        self.last_write = now
        _update_job(self.job_id, stage=stage, progress=round(min(99.5, progress), 1))

    def ffmpeg(self, args: list[str], work: Path, seconds: float, stage: str, low: float, high: float) -> None:
        self.check()
        self.report(stage, low, force=True)
        command = [find_tool("ffmpeg"), "-hide_banner", "-y", "-nostdin", "-v", "warning", "-nostats", "-stats_period", "0.5", "-progress", "pipe:1", *args]
        stalled = threading.Event()
        with open(work / "ffmpeg.log", "ab") as log:
            log.write(f"--- {stage}\n".encode())
            log.flush()
            with self.lock:
                if self.cancelled:
                    raise Cancelled
                self.process = process = subprocess.Popen(command, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, creationflags=_NO_WINDOW | _LOW_PRIORITY)
            bind_to_backend_lifetime(process)

            def stop_stalled():
                stalled.set()
                process.kill()

            timer = threading.Timer(STALL_SECONDS, stop_stalled)
            timer.start()
            position = -1
            try:
                for raw in process.stdout:
                    key, _, value = raw.decode("ascii", "replace").strip().partition("=")
                    if key == "out_time_us" and value.isdigit() and int(value) > position:
                        position = int(value)
                        timer.cancel()
                        timer = threading.Timer(STALL_SECONDS, stop_stalled)
                        timer.start()
                        self.report(stage, low + (high - low) * min(1.0, position / 1_000_000 / max(0.001, seconds)))
                code = process.wait()
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
                    process.wait()
                process.stdout.close()
        self.check()
        if stalled.is_set():
            raise MediaError("render_stalled", "FFmpeg stopped making progress, so the render was ended.", 500)
        if code:
            raise MediaError("ffmpeg_failed", _explain(work / "ffmpeg.log", stage), 500)


def _explain(log: Path, stage: str) -> str:
    text = log.read_text("utf-8", "replace")
    if "No space left on device" in text:
        return "The drive ran out of space while rendering."
    if "Cannot allocate memory" in text or "malloc of size" in text:
        return "There was not enough memory to render. Close other programs or choose 720p."
    if "Permission denied" in text:
        return "FFmpeg was not allowed to read or write a media file."
    if "Invalid data found" in text or "Error while decoding" in text:
        return "One of the media files could not be decoded. Import it again."
    return f"FFmpeg stopped while {stage[:1].lower()}{stage[1:]}. See the technical details."


def _diagnostics(work: Path) -> str | None:
    """The end of FFmpeg's log with local folders removed."""
    try:
        text = (work / "ffmpeg.log").read_text("utf-8", "replace")[-6000:]
    except OSError:
        return None
    for folder in (settings.resolved_media_dir(), Path.home()):
        for form in {str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")}:
            text = text.replace(form, "…")
    return text[-4000:].strip() or None


def _update_job(job_id: int, **values) -> None:
    with db_session.SessionLocal() as db:
        db.execute(update(RenderJob).where(RenderJob.id == job_id).values(**values))
        db.commit()


def _work_dir(job_id: int) -> Path:
    return settings.resolved_media_dir() / "work" / f"job-{job_id}"


def _draw_moving_maps(run: _Run, plan: Plan, work: Path) -> float:
    """Draw every animated map into its own file, and return the progress reached."""
    moving = [(clip, max(0, plan.first - clip.start), min(clip.end, plan.last) - clip.start) for clip in plan.visuals if clip.shot and clip.shot.moves and clip.start < plan.last and clip.end > plan.first]
    total = sum(last - first for _, first, last in moving)
    if not total:
        return 5
    # Drawing a map frame takes roughly as long as encoding a frame of video.
    share, done = 80 * total / (total + plan.frames), 0
    for number, (clip, first, last) in enumerate(moving):
        stage = "Drawing map movement" if len(moving) == 1 else f"Drawing map movement, map {number + 1} of {len(moving)}"

        def draw(args: list[str], before: int, after: int, longest: int, done: int = done, stage: str = stage) -> None:
            run.ffmpeg(args, work, max(1, longest) / plan.fps, stage, 5 + share * (done + before) / total, 5 + share * (done + after) / total)

        clip.source = map_render.sequence(clip.shot, first, last, plan.fps, *clip.still_size(plan), work, f"map{number}", draw)
        clip.drawn_from = first
        done += last - first
    return 5 + share


def _render(run: _Run, plan: Plan, work: Path, final: Path) -> dict:
    run.report("Drawing maps and titles", 1, force=True)
    stills: dict[int, Path] = {}
    for index, clip in enumerate(plan.visuals):
        run.check()
        if clip.start >= plan.last or clip.end <= plan.first:
            continue
        if clip.still:
            stills[index] = graphics.render_still(clip.still, *clip.still_size(plan), transparent=clip.is_text)
        elif clip.shot and not clip.shot.moves:
            stills[index] = map_render.still(clip.shot, *clip.still_size(plan))
    video_from = _draw_moving_maps(run, plan, work)

    chunks = split_chunks(plan)
    names = []
    for number, (begin, end) in enumerate(chunks):
        name = f"chunk{number:04d}.mp4"
        args, files = visual_command(plan, begin, end, stills, name)
        for file_name, content in files.items():
            (work / file_name).write_text(content, encoding="utf-8")
        stage = "Rendering video" if len(chunks) == 1 else f"Rendering video, part {number + 1} of {len(chunks)}"
        low, high = (video_from + (85 - video_from) * (edge - plan.first) / plan.frames for edge in (begin, end))
        run.ffmpeg(args, work, (end - begin) / plan.fps, stage, low, high)
        names.append(name)

    (work / "chunks.txt").write_text("".join(f"file {name}\n" for name in names), encoding="ascii")
    inputs, graph = audio_graph(plan, first_input=1)
    (work / "graph.txt").write_text(graph, encoding="utf-8")
    if plan.chapters:
        (work / "chapters.txt").write_text(chapter_file(plan.chapters), encoding="utf-8", newline="\n")
        inputs += ["-f", "ffmetadata", "-i", "chapters.txt", "-map_chapters", str(1 + inputs.count("-i"))]
    run.ffmpeg([
        "-f", "concat", "-i", "chunks.txt", *inputs, "-/filter_complex", "graph.txt", "-map", "0:v:0", "-map", "[audio]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "output.mp4",
    ], work, plan.seconds, "Mixing audio", 85, 96)

    run.report("Checking the finished video", 97, force=True)
    details = verify_output(work / "output.mp4", plan)
    run.check()
    final.parent.mkdir(parents=True, exist_ok=True)
    (work / "output.mp4").replace(final)
    return details


class RenderManager:
    """Runs one render at a time so FFmpeg cannot exhaust a small machine."""

    def __init__(self):
        self._lock = threading.Lock()
        self._runs: dict[int, tuple[_Run, Future]] = {}
        self._pool: ThreadPoolExecutor | None = None

    def submit(self, job_id: int, project_id: int, plan: Plan) -> None:
        run = _Run(job_id)
        with self._lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render")
            self._runs[job_id] = (run, self._pool.submit(self._work, run, project_id, plan))

    def _work(self, run: _Run, project_id: int, plan: Plan) -> None:
        work = _work_dir(run.job_id)
        name = f"render-{run.job_id}.mp4"
        final = renders_dir(project_id) / name
        outcome: dict = {"status": "failed", "stage": "Failed"}
        try:
            run.check()
            _update_job(run.job_id, status="running", stage="Preparing", progress=0.0)
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            details = _render(run, plan, work, final)
            outcome = {"status": "completed", "stage": "Finished", "progress": 100.0, "output_name": name, "output": details}
        except Cancelled:
            outcome = {"status": "cancelled", "stage": "Cancelled"}
        except MediaError as exc:
            outcome |= {"error": exc.message[:500], "diagnostics": _diagnostics(work)}
            logger.error("Render job %s failed: %s | %s", run.job_id, exc.message, outcome["diagnostics"])
        except Exception:
            logger.exception("Render job %s failed unexpectedly", run.job_id)
            outcome |= {"error": "The render stopped unexpectedly. Try again.", "diagnostics": _diagnostics(work)}
        finally:
            if outcome["status"] != "completed":
                final.unlink(missing_ok=True)
            shutil.rmtree(work, ignore_errors=True)
            try:
                _update_job(run.job_id, finished_at=datetime.now(UTC), **outcome)
            finally:
                with self._lock:
                    self._runs.pop(run.job_id, None)

    def cancel(self, job_id: int, wait: float = 10) -> None:
        with self._lock:
            entry = self._runs.get(job_id)
        if entry is None:
            return
        run, future = entry
        run.cancel()
        try:
            future.result(timeout=wait)
        except TimeoutError:
            pass  # A queued job behind another render records its cancellation when its turn comes.

    def shutdown(self) -> None:
        with self._lock:
            runs, pool, self._pool = [run for run, _ in self._runs.values()], self._pool, None
        for run in runs:
            run.cancel()
        if pool:
            pool.shutdown(wait=True)


manager = RenderManager()


def recover_interrupted_jobs(db: Session) -> None:
    """Mark renders that were cut off by a crash or forced exit, and remove only their own leftovers."""
    for job in db.scalars(select(RenderJob).where(RenderJob.status.in_(ACTIVE))).all():
        shutil.rmtree(_work_dir(job.id), ignore_errors=True)
        job.status, job.stage, job.finished_at = "failed", "Interrupted", datetime.now(UTC)
        job.error = "Rendering was interrupted when the application closed. Render again to continue."
    db.commit()


def active_jobs(project_id: int, db: Session) -> list[RenderJob]:
    return list(db.scalars(select(RenderJob).where(RenderJob.project_id == project_id, RenderJob.status.in_(ACTIVE))).all())


def start_render(timeline: ProductionTimeline, request: RenderRequest, db: Session) -> RenderJob:
    if active_jobs(timeline.project_id, db):
        raise MediaError("render_in_progress", "This project is already rendering. Wait for it to finish or cancel it.", 409)
    require_engine()
    plan = build_plan(timeline, request, db)
    # Chunks and the joined file exist together briefly, so allow for twice a generous bitrate.
    # Moving maps are drawn into lossless files first; flat map colours need well under a byte per pixel.
    map_frames = sum(clip.length + clip.tail for clip in plan.visuals if clip.shot and clip.shot.moves)
    require_free_space(settings.resolved_media_dir(), math.ceil((plan.seconds * 0.6 + map_frames * 0.5) * plan.width * plan.height))
    job = RenderJob(project_id=timeline.project_id, timeline_id=timeline.id, kind=request.kind, settings={
        "width": plan.width, "height": plan.height, "fps": plan.fps, "quality": plan.quality, "start_ms": round(plan.first * 1000 / plan.fps), "duration_ms": round(plan.seconds * 1000),
        "timeline_name": timeline.name, "timeline_revision": timeline.revision,
    })
    db.add(job)
    db.commit()
    if request.kind == "preview":
        old = db.scalars(select(RenderJob).where(RenderJob.project_id == timeline.project_id, RenderJob.kind == "preview", RenderJob.status.not_in(ACTIVE)).order_by(RenderJob.id.desc()).offset(KEEP_PREVIEWS - 1)).all()
        for row in old:
            delete_job(row, db)
    manager.submit(job.id, timeline.project_id, plan)
    return job


def job_file(job: RenderJob) -> Path | None:
    if job.status != "completed" or not job.output_name:
        return None
    path = renders_dir(job.project_id) / job.output_name
    return path if path.is_file() else None


def delete_job(job: RenderJob, db: Session) -> None:
    path = job_file(job)
    if path:
        try:
            path.unlink()
        except OSError as exc:
            raise MediaError("render_in_use", "This video is open in another program. Close it, then try again.", 409) from exc
    db.execute(delete(RenderJob).where(RenderJob.id == job.id))
    db.commit()


def job_out(job: RenderJob) -> dict:
    return {
        "id": job.id, "project_id": job.project_id, "timeline_id": job.timeline_id, "kind": job.kind, "status": job.status, "stage": job.stage, "progress": job.progress,
        "settings": job.settings, "output": job.output, "file_name": job.output_name, "available": job_file(job) is not None, "error": job.error, "diagnostics": job.diagnostics,
        "created_at": job.created_at, "finished_at": job.finished_at,
    }
