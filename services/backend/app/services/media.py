"""FFmpeg discovery, media probing, and managed media storage.

User files are copied into an application-managed folder and are never modified or deleted.
"""
import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import MediaAsset, Project

logger = logging.getLogger("geochronicle.media")

EXTENSIONS = {
    "image": {"png", "jpg", "jpeg", "webp"},
    "video": {"mp4", "mov", "m4v", "mkv", "webm", "avi", "wmv", "mpg", "mpeg", "ts"},
    "audio": {"mp3", "wav", "aac", "m4a", "flac", "ogg", "opus", "wma"},
    "subtitle": {"srt"},
}
IMAGE_DEMUXERS = {"png": "png_pipe", "mjpeg": "jpeg_pipe", "webp": "webp_pipe"}
# Only plain local containers may be opened. Playlist and concat formats, which can point at other
# files or URLs, are deliberately absent.
SAFE_INPUT = [
    "-protocol_whitelist", "file",
    "-format_whitelist", "mov,mp4,matroska,webm,avi,asf,mpeg,mpegts,mp3,wav,aac,flac,ogg,png_pipe,jpeg_pipe,webp_pipe",
]
MAX_ASSETS = 1000  # Per project.
MAX_ASSET_BYTES = 20 * 1024**3
MAX_SUBTITLE_BYTES = 5 * 1024**2
MAX_IMAGE_PIXELS = 100_000_000
MAX_DURATION_MS = 4 * 60 * 60 * 1000
FREE_SPACE_MARGIN = 200 * 1024**2
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class MediaError(Exception):
    """A media problem with a message that is safe to show to the user."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ── FFmpeg ────────────────────────────────────────────────────────────────────

def _reinstall(problem: str, otherwise: str) -> str:
    """The packaged app brings its own FFmpeg, so there the remedy is to install the app again."""
    return f"{problem} Install GeoChronicle again; your projects are kept." if settings.ffmpeg_dir else f"{problem} {otherwise}"


def find_tool(name: str) -> str:
    if settings.ffmpeg_dir:
        found = shutil.which(name, path=settings.ffmpeg_dir)
    else:
        found = shutil.which(name)
        if not found and os.environ.get("LOCALAPPDATA"):
            # WinGet adds this folder to PATH only for programs started afterwards.
            found = shutil.which(name, path=str(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Links"))
    if not found:
        raise MediaError("ffmpeg_missing", _reinstall("FFmpeg was not found.", "Install FFmpeg (including ffprobe), then restart GeoChronicle."), 503)
    return found


def run_tool(name: str, args: list[str], *, timeout: float = 60, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([find_tool(name), *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise MediaError("media_timeout", "FFmpeg took too long to read this media") from exc
    except OSError as exc:
        raise MediaError("ffmpeg_unusable", _reinstall("FFmpeg could not be started.", "Check its installation."), 503) from exc


def engine_status() -> dict:
    try:
        version = run_tool("ffmpeg", ["-version"], timeout=20)
        probe = run_tool("ffprobe", ["-version"], timeout=20)
        encoders = run_tool("ffmpeg", ["-hide_banner", "-encoders"], timeout=20).stdout.decode("utf-8", "replace")
        filters = run_tool("ffmpeg", ["-hide_banner", "-filters"], timeout=20).stdout.decode("utf-8", "replace")
    except MediaError as exc:
        return {"available": False, "version": None, "missing": [], "message": exc.message}
    if version.returncode or probe.returncode:
        return {"available": False, "version": None, "missing": [], "message": _reinstall("FFmpeg is present but does not work.", "Check its installation.")}
    match = re.search(r"ffmpeg version (\S+)", version.stdout.decode("utf-8", "replace"))
    missing = [label for label, text, pattern in (
        ("H.264 encoder (libx264)", encoders, r"\slibx264\s"),
        ("AAC encoder", encoders, r"\saac\s"),
        ("subtitle renderer (libass)", filters, r"\sass\s"),
    ) if not re.search(pattern, text)]
    return {
        "available": not missing,
        "version": match.group(1) if match else "unknown",
        "missing": missing,
        "message": f"This FFmpeg build cannot render: missing {', '.join(missing)}." if missing else None,
    }


def require_engine() -> dict:
    status = engine_status()
    if not status["available"]:
        raise MediaError("ffmpeg_unavailable", status["message"], 503)
    return status


_job_handle = None


def bind_to_backend_lifetime(process: subprocess.Popen) -> None:
    """Have Windows end this FFmpeg process if the backend itself is killed."""
    global _job_handle
    if os.name != "nt":
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    if _job_handle is None:
        handle = kernel.CreateJobObjectW(None, None)
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION is 144 bytes on 64-bit Windows; LimitFlags sits at offset 16.
        info = ctypes.create_string_buffer(144)
        ctypes.c_uint32.from_buffer(info, 16).value = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not handle or not kernel.SetInformationJobObject(handle, 9, info, len(info)):
            logger.warning("Could not create the FFmpeg job object")
            return
        _job_handle = handle
    if not kernel.AssignProcessToJobObject(_job_handle, int(process._handle)):
        logger.warning("Could not bind FFmpeg to the backend lifetime")


# ── Storage ───────────────────────────────────────────────────────────────────

def project_dir(project_id: int) -> Path:
    return settings.resolved_media_dir() / "projects" / str(int(project_id))


def asset_path(asset: MediaAsset) -> Path:
    return project_dir(asset.project_id) / "assets" / asset.storage_name


def thumbnail_path(asset: MediaAsset) -> Path:
    return project_dir(asset.project_id) / "thumbnails" / f"{Path(asset.storage_name).stem}.jpg"


def renders_dir(project_id: int) -> Path:
    return project_dir(project_id) / "renders"


def is_available(asset: MediaAsset) -> bool:
    try:
        return asset_path(asset).stat().st_size == asset.size_bytes
    except OSError:
        return False


def require_free_space(folder: Path, needed: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < needed + FREE_SPACE_MARGIN:
        raise MediaError("disk_full", f"Not enough free space on the media drive. About {max(1, (needed + FREE_SPACE_MARGIN) // 1024**2):,} MB is needed.", 507)


def remove_project_media(project_id: int) -> None:
    """Delete only the managed copies and renders of a deleted project."""
    folder = project_dir(project_id)
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            logger.warning("Some managed media of deleted project %s is still in use", project_id)


def remove_asset_files(asset: MediaAsset) -> None:
    for path in (asset_path(asset), thumbnail_path(asset)):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Managed media file for asset %s could not be removed yet", asset.id)


# ── Import ────────────────────────────────────────────────────────────────────

def _kind_for(extension: str) -> str:
    for kind, extensions in EXTENSIONS.items():
        if extension in extensions:
            return kind
    supported = ", ".join(sorted(set().union(*EXTENSIONS.values())))
    raise MediaError("unsupported_format", f"This file type is not supported. Use one of: {supported}.")


def probe(path: Path) -> dict:
    result = run_tool("ffprobe", ["-v", "error", *SAFE_INPUT, "-show_format", "-show_streams", "-of", "json", str(path)])
    try:
        data = json.loads(result.stdout or b"{}")
    except ValueError:
        data = {}
    if result.returncode or not data.get("streams"):
        raise MediaError("unreadable_media", "FFmpeg could not read this file. It may be damaged or in an unsupported format.")
    return data


def _seconds(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _measured_seconds(path: Path) -> float | None:
    """Read every packet for formats whose headers only estimate the duration."""
    result = run_tool("ffmpeg", ["-v", "error", *SAFE_INPUT, "-i", str(path), "-c", "copy", "-f", "null", "-progress", "pipe:1", "-"], timeout=600)
    times = re.findall(rb"out_time_us=(\d+)", result.stdout)
    return int(times[-1]) / 1_000_000 if times else None


def describe(path: Path, kind: str) -> dict:
    data = probe(path)
    streams = data["streams"]
    video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if kind == "image":
        if video is None or video.get("codec_name") not in IMAGE_DEMUXERS:
            raise MediaError("unreadable_media", "This file is not a valid PNG, JPEG, or WebP image.")
    elif kind == "video" and video is None:
        if audio is None:
            raise MediaError("unreadable_media", "This file contains no video or audio.")
        kind = "audio"
    elif kind == "audio" and audio is None:
        raise MediaError("unreadable_media", "This file contains no audio.")

    info = {"kind": kind, "duration_ms": None, "width": None, "height": None, "has_audio": audio is not None and kind != "image", "details": {}}
    if kind in ("image", "video"):
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
        if not width or not height or width * height > MAX_IMAGE_PIXELS:
            raise MediaError("unsupported_dimensions", "This picture size is not supported.")
        rotation = next((int(side.get("rotation", 0)) for side in video.get("side_data_list", []) if "rotation" in side), 0)
        info["width"], info["height"] = (height, width) if abs(rotation) % 180 == 90 else (width, height)
        info["details"]["video_codec"] = video.get("codec_name")
    if kind in ("video", "audio"):
        seconds = _seconds((video or {}).get("duration")) if kind == "video" else None
        seconds = seconds or _seconds(data.get("format", {}).get("duration"))
        if seconds is None or path.suffix.lower() in (".aac", ".mp3", ".ts"):
            seconds = _measured_seconds(path) or seconds
        if seconds is None or seconds < 0.05:
            raise MediaError("unreadable_media", "The duration of this file could not be read.")
        info["duration_ms"] = int(seconds * 1000)
        if info["duration_ms"] > MAX_DURATION_MS:
            raise MediaError("media_too_long", "Media files can be at most 4 hours long.")
        if audio:
            info["details"]["audio_codec"] = audio.get("codec_name")
    return info


def make_thumbnail(source: Path, target: Path, info: dict) -> None:
    """Decode one frame (or draw the waveform). Doubles as proof that the file really decodes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.stem}.partial.jpg")
    if info["kind"] == "audio":
        selection = ["-filter_complex", "[0:a:0]aformat=channel_layouts=mono,showwavespic=s=640x96:colors=#c4a568[v]", "-map", "[v]"]
        seek: list[str] = []
    else:
        selection = ["-map", "0:v:0", "-vf", "scale=w='min(320,iw)':h=-2,format=yuvj420p"]
        seek = ["-f", IMAGE_DEMUXERS[info["details"]["video_codec"]]] if info["kind"] == "image" else ["-ss", f"{min(1.0, info['duration_ms'] / 10_000):.3f}"]
    # Run beside the output so a "%" in the media path is never read as an image-sequence pattern.
    result = run_tool("ffmpeg", ["-v", "error", "-y", *SAFE_INPUT, *seek, "-i", str(source), *selection, "-frames:v", "1", "-update", "1", partial.name], timeout=600, cwd=target.parent)
    if result.returncode or not partial.exists() or not partial.stat().st_size:
        partial.unlink(missing_ok=True)
        raise MediaError("unreadable_media", "FFmpeg could not decode this file. It may be damaged or use an unsupported codec.")
    partial.replace(target)


def import_file(project_id: int, source_path: str) -> MediaAsset:
    """Copy, probe, and thumbnail a user-selected file. The caller persists the returned row."""
    source = Path(source_path)
    try:
        if "\0" in source_path or not source.is_absolute() or not source.is_file():
            raise MediaError("file_not_found", "The selected file could not be found.", 404)
        size = source.stat().st_size
    except (OSError, ValueError) as exc:
        raise MediaError("file_not_found", "The selected file could not be opened.", 404) from exc
    extension = source.suffix.lower().lstrip(".")
    kind = _kind_for(extension)
    if not size:
        raise MediaError("empty_file", "The selected file is empty.")
    if size > (MAX_SUBTITLE_BYTES if kind == "subtitle" else MAX_ASSET_BYTES):
        raise MediaError("file_too_large", "The selected file is too large to import.")
    folder = project_dir(project_id) / "assets"
    require_free_space(folder, size)

    token = uuid.uuid4().hex
    partial, final = folder / f"{token}.partial.{extension}", folder / f"{token}.{extension}"
    thumbnail = project_dir(project_id) / "thumbnails" / f"{token}.jpg"
    try:
        shutil.copyfile(source, partial)
        if kind == "subtitle":
            cues, _ = parse_srt(partial.read_bytes())
            info = {"kind": kind, "duration_ms": cues[-1]["end_ms"], "width": None, "height": None, "has_audio": False, "details": {"cues": len(cues)}}
        else:
            info = describe(partial, kind)
            make_thumbnail(partial, thumbnail, info)
        size = partial.stat().st_size
        partial.replace(final)
    except OSError as exc:
        thumbnail.unlink(missing_ok=True)
        raise MediaError("import_failed", "The file could not be copied into the project.", 500) from exc
    except MediaError:
        thumbnail.unlink(missing_ok=True)
        raise
    finally:
        partial.unlink(missing_ok=True)
    return MediaAsset(project_id=project_id, name=source.name[:255], storage_name=final.name, size_bytes=size, **info)


def add_to_project(project_id: int, source_path: str, db: Session, *, name: str | None = None, details: dict | None = None) -> MediaAsset:
    """Import a file and save it as project media."""
    if (db.scalar(select(func.count(MediaAsset.id)).where(MediaAsset.project_id == project_id)) or 0) >= MAX_ASSETS:
        raise MediaError("too_many_assets", f"A project can hold at most {MAX_ASSETS} media files")
    db.rollback()  # Copying can take minutes; do not hold a read transaction open meanwhile.
    asset = import_file(project_id, source_path)
    asset.name = (name or asset.name)[:255]
    asset.details = {**asset.details, **(details or {})}
    try:
        if db.get(Project, project_id) is None:
            raise MediaError("project_not_found", "The project was deleted during the import", 404)
        db.add(asset)
        db.commit()
    except Exception:
        db.rollback()
        remove_asset_files(asset)
        raise
    db.refresh(asset)
    return asset


# ── SubRip subtitles ──────────────────────────────────────────────────────────

_CUE_TIME = re.compile(r"^\s*(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{1,3})\s*-->\s*(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{1,3})")
MAX_CUES = 2000


def parse_srt(raw: bytes) -> tuple[list[dict], int]:
    """Return ordered, non-overlapping cues and how many needed their end time shortened."""
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MediaError("subtitle_encoding", "Save this subtitle file as UTF-8, then import it again.") from exc
    cues: list[dict] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n").strip()):
        lines = block.split("\n")
        index = next((i for i, line in enumerate(lines[:2]) if "-->" in line), None)
        if index is None:
            raise MediaError("invalid_subtitles", f"Subtitle entry {len(cues) + 1} has no timing line.")
        match = _CUE_TIME.match(lines[index])
        if not match:
            raise MediaError("invalid_subtitles", f"Subtitle entry {len(cues) + 1} has an invalid timestamp.")
        h1, m1, s1, f1, h2, m2, s2, f2 = match.groups()
        start = (int(h1) * 3600 + int(m1) * 60 + int(s1)) * 1000 + int(f1.ljust(3, "0"))
        end = (int(h2) * 3600 + int(m2) * 60 + int(s2)) * 1000 + int(f2.ljust(3, "0"))
        if end <= start or end > MAX_DURATION_MS:
            raise MediaError("invalid_subtitles", f"Subtitle entry {len(cues) + 1} ends before it starts or is too long.")
        content = re.sub(r"</?[a-zA-Z][^>]*>|\{\\[^}]*\}", "", "\n".join(lines[index + 1:])).strip()
        if content:
            cues.append({"start_ms": start, "end_ms": end, "text": content[:2000]})
        if len(cues) > MAX_CUES:
            raise MediaError("invalid_subtitles", f"Subtitle files can hold at most {MAX_CUES} entries.")
    if not cues:
        raise MediaError("invalid_subtitles", "This subtitle file contains no entries.")
    cues.sort(key=lambda cue: (cue["start_ms"], cue["end_ms"]))
    adjusted = 0
    result: list[dict] = []
    for cue in cues:
        if result and result[-1]["end_ms"] > cue["start_ms"]:
            adjusted += 1
            if cue["start_ms"] - result[-1]["start_ms"] < 100:
                # Two entries shown together become one entry with both lines.
                result[-1]["text"] = f"{result[-1]['text']}\n{cue['text']}"[:2000]
                result[-1]["end_ms"] = max(result[-1]["end_ms"], cue["end_ms"])
                continue
            result[-1]["end_ms"] = cue["start_ms"]
        result.append(cue)
    return [cue for cue in result if cue["end_ms"] - cue["start_ms"] >= 100] or result[:1], adjusted
