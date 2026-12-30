"""Checks a packaged GeoChronicle backend as a user would: create, edit, render, cancel, restart, recover.

    python tests/release/acceptance.py --app <folder with backend\\ and ffmpeg\\> --work <empty folder> [--full]

Without --app the source backend and the FFmpeg on PATH are used. The work folder holds all data; the real
GeoChronicle folder is refused. --full renders at 1080p in standard quality instead of a 720p draft.
AI providers are not contacted: the run only checks that generation without a key is refused.
"""
import argparse
import atexit
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
TOKEN = "acceptance-test-token"
NO_WINDOW = 0x08000000


class Checks:
    def __init__(self):
        self.results = []

    def __call__(self, name: str, passed, detail="") -> None:
        self.results.append({"check": name, "passed": bool(passed), "detail": str(detail)})
        print(f"{'PASS' if passed else 'FAIL'}  {name}{f'  [{detail}]' if detail != '' else ''}", flush=True)


class Backend:
    def __init__(self, app: Path | None, data: Path, ffmpeg_dir: Path | None):
        self.app, self.data, self.ffmpeg_dir, self.process = app, data, ffmpeg_dir, None

    def start(self, port: int | None = None, wait: bool = True) -> float:
        if port is None:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
        self.port = port
        environment = dict(os.environ, GEOCHRONICLE_DATA_DIR=str(self.data), GEOCHRONICLE_AUTH_TOKEN=TOKEN, GEOCHRONICLE_PORT=str(port), GEOCHRONICLE_TEST_MODE="1", PYTHONUTF8="1")
        environment["GEOCHRONICLE_CREDENTIAL_SERVICE"] = "GeoChronicle-acceptance-test"  # Never finds, and never uses, a real API key.
        for name in ("GEOCHRONICLE_DATABASE_URL", "GEOCHRONICLE_MEDIA_DIR", "GEMINI_API_KEY"):
            environment.pop(name, None)
        if self.app:
            # Nothing installed on this computer may help: no Python, no FFmpeg, only Windows itself.
            environment["PATH"] = f"{os.environ['SystemRoot']}\\System32;{os.environ['SystemRoot']}"
            environment = {key: value for key, value in environment.items() if not key.startswith(("PYTHON", "VIRTUAL_ENV")) or key == "PYTHONUTF8"}
            command, folder = [str(self.app / "backend" / "geochronicle-backend.exe")], self.app / "backend"
        else:
            folder = REPOSITORY / "services" / "backend"
            command = [str(folder / ".venv" / "Scripts" / "python.exe"), "run.py"]
        if self.ffmpeg_dir:
            environment["GEOCHRONICLE_FFMPEG_DIR"] = str(self.ffmpeg_dir)
        self.data.mkdir(parents=True, exist_ok=True)
        self.log = open(self.data / "acceptance-backend.log", "ab")
        began = time.monotonic()
        self.process = subprocess.Popen(command, cwd=folder, env=environment, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log, creationflags=NO_WINDOW)
        started.add(self.process.pid)
        atexit.register(self.process.kill)  # Does nothing if it ended before.
        while wait:
            if self.process.poll() is not None:
                raise RuntimeError(f"The backend ended with code {self.process.returncode}")
            try:
                if self.call("GET", "/health")["status"]:
                    break
            except (OSError, KeyError):
                pass
            if time.monotonic() - began > 60:
                raise RuntimeError("The backend did not start in 60 seconds")
            time.sleep(0.05)
        return time.monotonic() - began

    def call(self, method: str, path: str, body=None, status: int | None = None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/v1{path}", method=method, data=None if body is None else json.dumps(body).encode(), headers={"X-Geo-Token": TOKEN, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw, code, kind = response.read(), response.status, response.headers.get("content-type", "")
        except urllib.error.HTTPError as error:
            raw, code, kind = error.read(), error.code, error.headers.get("content-type", "")
        if status is None and code >= 400 or status is not None and code != status:
            raise AssertionError(f"{method} {path} gave {code}: {raw[:600].decode('utf-8', 'replace')}")
        return json.loads(raw) if raw and "json" in kind else raw

    def stop(self) -> int:
        self.call("POST", "/internal/shutdown")
        code = self.process.wait(20)
        self.log.close()
        return code


def tool(name: str, ffmpeg_dir: Path | None) -> str:
    return str(ffmpeg_dir / f"{name}.exe") if ffmpeg_dir else name


started: set[int] = set()  # The process ids of every backend this run has started.


FFMPEG, EVERYTHING = ("ffmpeg.exe", "ffprobe.exe"), ("ffmpeg.exe", "ffprobe.exe", "geochronicle-backend.exe")


def processes_in(folder: Path, wanted: tuple[str, ...] = FFMPEG) -> list[int]:
    """Programs of this run that are still there: they name the work folder, or descend from a backend started here."""
    script = "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.Name)|$($_.CommandLine)\" }"
    output = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    rows = [line.split("|", 3) for line in output.splitlines() if re.match(r"\d+\|\d+\|", line)]
    ours, size = set(started), 0
    while size != len(ours):
        size = len(ours)
        ours |= {int(pid) for pid, parent, *_ in rows if int(parent) in ours}
    place = str(folder).lower().replace("/", "\\")
    return [int(pid) for pid, _, name, command in rows if name.lower() in wanted and (int(pid) in ours or place in command.lower().replace("/", "\\"))]


uid = 0


def clip(kind: str, start: float, length: float, **fields) -> dict:
    global uid
    uid += 1
    return {"uid": f"accept-{uid:06d}", "kind": kind, "start_ms": round(start * 1000), "duration_ms": round(length * 1000), **fields}


def track(kind: str, name: str, clips: list, **fields) -> dict:
    global uid
    uid += 1
    return {"uid": f"track-{uid:06d}", "kind": kind, "name": name, "clips": clips, **fields}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    options = parser.parse_args()
    work = options.work.resolve()
    real = (Path(os.environ["LOCALAPPDATA"]) / "GeoChronicle").resolve()
    if work == real or real in work.parents:
        parser.error("The work folder must not be inside the real GeoChronicle folder")
    if work.exists() and any(work.iterdir()):
        parser.error("The work folder must be empty")
    app = options.app.resolve() if options.app else None
    ffmpeg_dir = app / "ffmpeg" if app else None
    data, media = work / "data", work / "Médias & 100% tests"
    media.mkdir(parents=True)
    check = Checks()

    def ffmpeg(*arguments: str) -> bytes:
        result = subprocess.run([tool("ffmpeg", ffmpeg_dir), "-v", "error", "-y", "-nostdin", *arguments], capture_output=True, timeout=600, creationflags=NO_WINDOW)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", "replace")[-1500:])
        return result.stdout

    # ── Media ────────────────────────────────────────────────────────────────
    # The first video flashes white and beeps at 3 seconds, which shows whether sound and picture stay together.
    ffmpeg("-f", "lavfi", "-i", "color=0x203040:s=1280x720:r=30:d=8,drawbox=c=white:t=fill:enable='between(t,3,3.1999)'", "-f", "lavfi", "-i", "aevalsrc=0.5*sin(2*PI*1000*t)*between(t\\,3\\,3.2):d=8:s=48000", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(media / "flash.mp4"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25:d=8", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(media / "pattern.mp4"))
    ffmpeg("-f", "lavfi", "-i", "gradients=s=1080x1920:r=30:d=8:c0=0x205080:c1=0xd08030", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(media / "tall.mp4"))
    ffmpeg("-f", "lavfi", "-i", "color=0xb4643c:s=1600x900", "-frames:v", "1", "-update", "1", str(media / "photo.png"))
    ffmpeg("-f", "lavfi", "-i", "color=0x00c060:s=400x400", "-frames:v", "1", "-update", "1", str(media / "badge.png"))
    ffmpeg("-f", "lavfi", "-i", "sine=300:d=6", str(media / "narration.wav"))
    ffmpeg("-f", "lavfi", "-i", "sine=2500:d=50", str(media / "music.mp3"))

    # ── First start ──────────────────────────────────────────────────────────
    backend = Backend(app, data, ffmpeg_dir)
    seconds = backend.start()
    check("backend starts on an empty data folder", True, f"{seconds:.1f} s")
    database = backend.call("GET", "/system/database")
    check("a new database is complete and sound", database["revision"] == "0013_ai_engine" and not database["problems"], database["revision"])
    project = backend.call("POST", "/projects", {"name": "Acceptance: the amber road", "aspect_ratio": "16:9"}, 201)["id"]
    base = f"/projects/{project}/production"
    engine = backend.call("GET", f"{base}/engine")
    check("FFmpeg is found and can render", engine["available"], engine["version"])
    providers = backend.call("GET", "/ai/providers")
    check("Gemini is the main provider and writes text", providers["providers"][0]["id"] == "google" and len(providers["text"]["tasks"]) == 5 and backend.call("GET", "/providers")["ai_provider"] == "gemini")
    check("AI providers are listed without keys", len(providers["providers"]) == 4 and not re.search(r"sk-|api_key\"", json.dumps(providers)), len(providers["providers"]))

    # ── Media and maps ───────────────────────────────────────────────────────
    assets = {file.stem: backend.call("POST", f"{base}/assets", {"path": str(file)}, 201) for file in sorted(media.iterdir())}
    check("media is imported", len(assets) == 7 and assets["pattern"]["duration_ms"] == 8000, ", ".join(assets))
    board = backend.call("POST", f"/projects/{project}/storyboards", {"title": "Amber road"}, 201)
    scene = backend.call("POST", f"/storyboards/{board['id']}/scenes?project_id={project}", {"title": "Aquileia"}, 201)
    check("a storyboard scene is created", scene["title"] == "Aquileia")

    def new_map(name: str, lat: float, lon: float, zoom: float) -> int:
        return backend.call("POST", f"/geo/projects/{project}/scenes", {"name": name, "center_lat": lat, "center_lon": lon, "zoom": zoom}, 201)["id"]

    city, road = new_map("Aquileia", 45.8, 13.4, 4), new_map("Amber road", 50, 16, 4)
    marker = backend.call("POST", f"/geo/scenes/{city}/markers?project_id={project}", {"label": "Aquileia", "latitude": 45.77, "longitude": 13.37, "category": "city"}, 201)
    backend.call("POST", f"/geo/scenes/{road}/routes?project_id={project}", {"name": "Amber road", "route_type": "trade", "color": "#ffb020", "width": 4, "points": [[18.65, 54.35], [17.03, 51.1], [16.37, 48.2], [13.37, 45.77]]}, 201)
    cameras = {
        city: backend.call("POST", f"/geo/scenes/{city}/camera/preset?project_id={project}", {"preset": "city_focus", "duration_ms": 8000, "marker_id": marker["id"]}),
        road: backend.call("POST", f"/geo/scenes/{road}/camera/preset?project_id={project}", {"preset": "trade_route", "duration_ms": 8000}),
    }
    saved = [backend.call("PATCH", f"/geo/scenes/{scene_id}?project_id={project}", {"camera": camera})["camera"]["keyframes"] for scene_id, camera in cameras.items()]
    check("camera presets fill keyframes, saved with the map", all(len(keyframes) >= 2 for keyframes in saved), [len(keyframes) for keyframes in saved])

    # ── Timeline ─────────────────────────────────────────────────────────────
    timeline = backend.call("POST", f"{base}/timelines", {"name": "Main timeline"}, 201)

    def asset(name: str, start: float, length: float, **fields) -> dict:
        return clip("asset", start, length, asset_id=assets[name]["id"], **fields)

    def text(preset: str, words: str, start: float, length: float, **style) -> dict:
        return clip("text", start, length, text=words, fade_in_ms=300, fade_out_ms=300, text_style={"preset": preset, **style})

    timeline["tracks"] = [
        track("visual", "Footage", [
            asset("flash", 0, 5),
            clip("geo_scene", 5, 8, geo_scene_id=city, crossfade_ms=1000),
            asset("pattern", 13, 5, source_in_ms=1000, effects={"look": "sepia", "contrast": 10}),
            clip("geo_scene", 18, 8, geo_scene_id=road, crossfade_ms=1000, effects={"transition": "dissolve"}),
            asset("photo", 26, 6, effects={"placement": {"scale": 1}, "move_to": {"scale": 1.4, "x": 10, "y": 0}}),
            asset("tall", 32, 8, fit="cover", fade_out_ms=1500),
        ]),
        track("visual", "Badge", [asset("badge", 27, 4, effects={"placement": {"scale": 0.3, "x": 35, "y": -30}, "opacity": 0.8})]),
        track("visual", "Titles", [
            text("title", "The Amber Road", 0.5, 2, size=96, bold=True),
            text("lower_third", "Aquileia\nGateway to the north", 8, 4, x=6, y=84, align="left", size=48, background="box"),
            text("history", "Roman trade", 20, 5, y=88, size=36, history={"start": -200, "end": 500, "from_year": 14, "to_year": 180}),
        ]),
        track("audio", "Narration", [asset("narration", 14, 6)], role="narration"),
        track("audio", "Music", [asset("music", 7, 30, volume=0.5, fade_in_ms=500, fade_out_ms=2000)], role="music", duck=True),
        track("subtitle", "Subtitles", [clip("subtitle", 14.5, 4, text="Amber came from the Baltic coast.")]),
    ]
    timeline["chapters"] = [{"uid": f"chapter-{index:04d}", "title": title, "start_ms": start} for index, (title, start) in enumerate([("Opening", 0), ("Aquileia", 5000), ("The road", 18000), ("Legacy", 26000)])]
    timeline["export_settings"] = {"resolution": "1080p", "fps": 30, "quality": "standard"} if options.full else {"resolution": "720p", "fps": 30, "quality": "draft"}

    def save(document: dict) -> dict:
        return backend.call("PUT", f"{base}/timelines/{document['id']}", {key: document[key] for key in ("revision", "name", "subtitle_style", "export_settings", "tracks", "chapters")})

    timeline = save(timeline)
    check("the timeline is saved without problems", not timeline["issues"], timeline["issues"] or f"{timeline['duration_ms']} ms")

    def render(document_id: int, where: str = base, **request) -> dict:
        job = backend.call("POST", f"{where}/timelines/{document_id}/renders", request, 202)
        until = time.monotonic() + 900
        while job["status"] in ("queued", "running") and time.monotonic() < until:
            time.sleep(0.2)
            job = backend.call("GET", f"{where}/renders/{job['id']}")
        if job["status"] != "completed":
            raise AssertionError(f"Render {job['status']}: {job['error']} {job['diagnostics']}")
        return job

    began = time.monotonic()
    job = render(timeline["id"], kind="final")
    movie = Path(backend.call("GET", f"{base}/renders/{job['id']}/location")["path"])
    check("the video is rendered", movie.is_file(), f"{time.monotonic() - began:.0f} s, {movie.stat().st_size / 1e6:.1f} MB")

    # ── The file ─────────────────────────────────────────────────────────────
    probe = json.loads(subprocess.run([tool("ffprobe", ffmpeg_dir), "-v", "error", "-count_frames", "-show_format", "-show_streams", "-show_chapters", "-of", "json", str(movie)], capture_output=True, check=True, creationflags=NO_WINDOW).stdout)
    picture, sound = (next(stream for stream in probe["streams"] if stream["codec_type"] == kind) for kind in ("video", "audio"))
    size = (1920, 1080) if options.full else (1280, 720)
    check("codecs are H.264 (yuv420p) and AAC", (picture["codec_name"], picture["pix_fmt"], sound["codec_name"]) == ("h264", "yuv420p", "aac"))
    check("resolution, aspect ratio, and frame rate", (picture["width"], picture["height"], picture["r_frame_rate"], picture.get("sample_aspect_ratio", "1:1")) == (*size, "30/1", "1:1"), f"{picture['width']}x{picture['height']} {picture['r_frame_rate']}")
    check("the frame count is exact", int(picture["nb_read_frames"]) == 1200, picture["nb_read_frames"])
    lengths = float(probe["format"]["duration"]), float(picture["duration"]), float(sound["duration"])
    check("file, picture, and sound have the planned length", all(abs(length - 40) < 0.05 for length in lengths), lengths)
    chapters = [(chapter["tags"]["title"], float(chapter["start_time"])) for chapter in probe["chapters"]]
    check("chapters", chapters == [("Opening", 0.0), ("Aquileia", 5.0), ("The road", 18.0), ("Legacy", 26.0)], chapters)
    decode = subprocess.run([tool("ffmpeg", ffmpeg_dir), "-v", "error", "-xerror", "-nostdin", "-i", str(movie), "-f", "null", "-"], capture_output=True, creationflags=NO_WINDOW)
    check("every frame decodes without an error", decode.returncode == 0 and not decode.stderr, decode.stderr[-200:].decode("utf-8", "replace"))

    def frame(path: Path, at: float, width: int = 64, height: int = 36, crop: str = "") -> bytes:
        return ffmpeg("-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1", "-vf", f"{crop}scale={width}:{height}:flags=area:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")

    def level(start: float, length: float, frequency: int) -> float:
        result = subprocess.run([tool("ffmpeg", ffmpeg_dir), "-nostdin", "-ss", str(start), "-t", str(length), "-i", str(movie), "-vn", "-af", f"bandpass=f={frequency}:w=60,volumedetect", "-f", "null", "-"], capture_output=True, creationflags=NO_WINDOW)
        return float(re.search(rb"mean_volume: (-?[\d.]+|-inf) dB", result.stderr).group(1))

    flash = next((index for index in range(80, 100) if min(frame(movie, index / 30 - 0.005, 1, 1)) > 200), None)
    samples = ffmpeg("-ss", "2", "-t", "2", "-i", str(movie), "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-")
    beep = next((2 + index / 48000 for index in range(len(samples) // 2) if abs(int.from_bytes(samples[index * 2:index * 2 + 2], "little", signed=True)) > 1500), None)
    check("sound and picture are together (flash and beep at 3 s)", flash is not None and beep is not None and abs(flash / 30 - beep) < 0.045, f"flash {flash and flash / 30:.3f} s, beep {beep and round(beep, 3)} s")
    quiet, normal = level(15, 4, 2500), level(27, 4, 2500)
    check("music is lowered under the narration", 6 < normal - quiet < 30, f"{normal} dB, under speech {quiet} dB")
    check("narration is heard where it was placed", level(15, 4, 300) > -35 > level(27, 4, 300) + 10, f"{level(15, 4, 300)} dB, elsewhere {level(27, 4, 300)} dB")

    def difference(first: bytes, second: bytes) -> float:
        return sum(abs(a - b) for a, b in zip(first, second)) / len(first)

    check("the map camera moves", difference(frame(movie, 7), frame(movie, 12.5)) > 4, f"{difference(frame(movie, 7), frame(movie, 12.5)):.1f}")
    check("the route camera moves", difference(frame(movie, 19.5), frame(movie, 22)) > 4, f"{difference(frame(movie, 19.5), frame(movie, 22)):.1f}")
    badge = frame(movie, 29, 1, 1, "crop=20:20:iw*0.85:ih*0.2,")
    check("the overlay picture is in place", badge[1] > badge[0] and badge[1] > badge[2], tuple(badge))
    check("the end fades to black", max(frame(movie, 39.95, 1, 1)) < 24, tuple(frame(movie, 39.95, 1, 1)))
    preview = render(timeline["id"], kind="preview", start_ms=8000, end_ms=12000)
    short = Path(backend.call("GET", f"{base}/renders/{preview['id']}/location")["path"])
    drift = max(difference(frame(short, at), frame(movie, 8 + at)) for at in (0.5, 2, 3.5))
    check("a rendered preview shows the same frames as the video", drift < 3, f"largest mean difference {drift:.2f} of 255")
    sheet = work / "contact-sheet.png"
    ffmpeg("-i", str(movie), "-vf", "fps=1/2,scale=480:-2,tile=5x4", "-frames:v", "1", "-update", "1", str(sheet))

    # ── Cancel ───────────────────────────────────────────────────────────────
    before = backend.call("GET", f"{base}/timelines/{timeline['id']}")
    files_before = {file for file in data.rglob("*") if file.is_file()}
    long_job = backend.call("POST", f"{base}/timelines/{timeline['id']}/renders", {"kind": "final"}, 202)
    until = time.monotonic() + 30
    while time.monotonic() < until and not (running := processes_in(work)):
        time.sleep(0.1)
    backend.call("POST", f"{base}/renders/{long_job['id']}/cancel")
    began = time.monotonic()
    while backend.call("GET", f"{base}/renders/{long_job['id']}")["status"] in ("queued", "running") and time.monotonic() - began < 20:
        time.sleep(0.1)
    state = backend.call("GET", f"{base}/renders/{long_job['id']}")["status"]
    check("cancelling stops the render", running and state == "cancelled", f"{state} after {time.monotonic() - began:.1f} s, FFmpeg processes seen: {len(running)}")
    time.sleep(1)
    check("no FFmpeg process stays behind", not processes_in(work))
    left = {str(file.relative_to(data)) for file in data.rglob("*") if file.is_file()} - {str(file.relative_to(data)) for file in files_before}
    check("no partial files stay behind", not left, left or "")
    check("the project is unchanged by cancelling", backend.call("GET", f"{base}/timelines/{timeline['id']}") == before)

    # ── Template, AI without a key, backup ───────────────────────────────────
    templates = backend.call("GET", "/templates")
    listed = templates["templates"] if isinstance(templates, dict) else templates
    border = next(item for item in listed if "Border" in item["name"])
    made = backend.call("POST", f"/templates/{border['id']}/projects", {"name": "From a template"}, 201)
    where = f"/projects/{made['project']['id']}/production"
    from_template = render(made["timeline_id"], where, kind="preview", start_ms=0, end_ms=4000)
    check("a project made from a template renders", from_template["output"]["duration_ms"] >= 3900, f"{len(listed)} templates; {border['name']}")
    image_model = next(item for item in providers["providers"] if item["id"] == "openai")["models"][0]["id"]
    refusal = backend.call("POST", f"/projects/{project}/generation/jobs", {"kind": "image", "provider": "openai", "model": image_model, "prompt": "A Roman road"}, 409)
    check("AI generation without a key is refused", "key" in refusal["detail"]["message"].lower(), refusal["detail"]["message"])
    refusal = backend.call("POST", f"/projects/{project}/ai/tasks", {"task": "script"}, 409)
    check("AI text without a key is refused", refusal["detail"]["code"] == "credentials_missing", refusal["detail"]["message"])
    backup = backend.call("POST", "/system/backups", {}, 201)
    check("a manual backup is made", (data / "backups" / backup["name"]).is_file(), backup["name"])

    # ── Restart, crash, broken installations ─────────────────────────────────
    check("the backend shuts down in order", backend.stop() == 0)
    seconds = backend.start()
    again = backend.call("GET", f"{base}/timelines/{timeline['id']}")
    check("the project is there after a restart", {key: again[key] for key in ("tracks", "chapters")} == {key: before[key] for key in ("tracks", "chapters")}, f"{seconds:.1f} s")
    job = backend.call("POST", f"{base}/timelines/{timeline['id']}/renders", {"kind": "final"}, 202)
    until = time.monotonic() + 30
    while time.monotonic() < until and not processes_in(work):
        time.sleep(0.1)
    backend.process.kill()
    backend.process.wait(10)
    time.sleep(2)
    check("FFmpeg ends with a killed backend", not processes_in(work))
    backend.start()
    interrupted = backend.call("GET", f"{base}/renders/{job['id']}")
    check("an interrupted render is reported after a restart", interrupted["status"] in ("failed", "cancelled"), interrupted["error"])
    check("the database is sound after the crash", not backend.call("GET", "/system/database")["problems"])
    second = Backend(app, work / "second", ffmpeg_dir)
    second.start(port=backend.port, wait=False)
    check("a port in use is reported by exit code 23", second.process.wait(60) == 23, second.process.returncode)
    backend.stop()

    broken = work / "broken-ffmpeg"
    broken.mkdir()
    for name, content, label in (("missing", None, "missing"), ("damaged", b"MZ not a program", "damaged")):
        if content:
            (broken / "ffmpeg.exe").write_bytes(content)
            (broken / "ffprobe.exe").write_bytes(content)
        other = Backend(app, data, broken)
        other.start()
        engine = other.call("GET", f"{base}/engine")
        check(f"{label} FFmpeg is explained and the app still starts", not engine["available"] and "again" in engine["message"], engine["message"])
        other.stop()

    for name, spoil, code in (("newer", None, 22), ("damaged", b"\xff" * 6000, 21)):
        copy = work / name
        copy.mkdir()
        shutil.copy(data / "geochronicle.db", copy)
        if spoil:
            with open(copy / "geochronicle.db", "r+b") as file:
                file.seek(4096)
                file.write(spoil * 4)
        else:
            connection = sqlite3.connect(copy / "geochronicle.db")
            connection.execute("UPDATE alembic_version SET version_num='9999_future'")
            connection.commit()
            connection.close()
        content = (copy / "geochronicle.db").read_bytes()
        other = Backend(app, copy, ffmpeg_dir)
        other.start(wait=False)
        result = other.process.wait(60)
        check(f"a {name} database is left untouched, exit code {code}", result == code and (copy / "geochronicle.db").read_bytes() == content, result)

    check("no process stays behind", not processes_in(work, EVERYTHING) and not (app and processes_in(app, EVERYTHING)))
    failed = [item for item in check.results if not item["passed"]]
    (work / "results.json").write_text(json.dumps(check.results, indent=1, ensure_ascii=False), "utf-8")
    print(f"\n{len(check.results) - len(failed)} passed, {len(failed)} failed\nVideo: {movie}\nFrames: {sheet}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
