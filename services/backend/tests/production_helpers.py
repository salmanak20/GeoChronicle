"""Small deterministic media and output inspection for the production tests. Everything is generated locally by FFmpeg."""
import re
import subprocess
import time
from pathlib import Path

HEADERS = {"X-Geo-Token": "test-only-token"}


def ffmpeg(*args: str) -> bytes:
    result = subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", *args], capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    return result.stdout


def make_media(folder: Path) -> dict[str, Path]:
    """Solid colours and pure tones, in a folder whose name exercises path escaping."""
    folder = folder / "It's 100% [test], media;é"
    folder.mkdir(parents=True)
    files = {name: folder / name for name in ("red.png", "green.jpg", "yellow.webp", "blue.mp4", "tone.mp3", "tone.wav", "tone.aac", "captions.srt")}
    ffmpeg("-f", "lavfi", "-i", "color=0xff0000:s=640x360,format=rgb24", "-frames:v", "1", "-update", "1", "-f", "image2pipe", "-c:v", "png", str(files["red.png"]))
    ffmpeg("-f", "lavfi", "-i", "color=0x00ff00:s=360x360", "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", str(files["green.jpg"]))
    ffmpeg("-f", "lavfi", "-i", "color=0xffff00:s=640x360", "-frames:v", "1", "-f", "webp", str(files["yellow.webp"]))
    # The final half second turns magenta, which exposes any frame-timing mistake at the end of a clip.
    ffmpeg("-f", "lavfi", "-i", "color=0x0000ff:s=640x360:r=30:d=3,drawbox=c=0xff00ff:t=fill:enable='gte(t,2.5)'", "-f", "lavfi", "-i", "sine=1000:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(files["blue.mp4"]))
    for name in ("tone.mp3", "tone.wav", "tone.aac"):
        ffmpeg("-f", "lavfi", "-i", "sine=440:d=4", str(files[name]))
    files["captions.srt"].write_text("\ufeff1\n00:00:00,500 --> 00:00:01,500\n<i>Hello</i>\n\n2\n00:00:02,000 --> 00:00:03,000\nیہ اردو ہے\n", encoding="utf-8")
    return files


def pixel(path: Path, seconds: float, x: float = 0.5, y: float = 0.5) -> tuple[int, int, int]:
    raw = ffmpeg("-ss", f"{seconds:.3f}", "-i", str(path), "-frames:v", "1", "-vf", f"crop=2:2:iw*{x}:ih*{y},scale=1:1:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")
    return tuple(raw[:3])


def is_colour(actual, expected, tolerance: int = 14) -> bool:
    return all(abs(a - b) <= tolerance for a, b in zip(actual, expected))


def loudness(path: Path, start: float, duration: float, frequency: int | None = None) -> float:
    """Mean level in dB, optionally only around one frequency."""
    chain = f"bandpass=f={frequency}:w=60," if frequency else ""
    result = subprocess.run(["ffmpeg", "-nostdin", "-ss", str(start), "-t", str(duration), "-i", str(path), "-vn", "-af", f"{chain}volumedetect", "-f", "null", "-"], capture_output=True, timeout=60)
    return float(re.search(rb"mean_volume: (-?[\d.]+|-inf) dB", result.stderr).group(1))


class Studio:
    """Thin wrapper over the production API for one project."""

    def __init__(self, client, name: str = "Production", **project):
        self.client = client
        self.project_id = client.post("/api/v1/projects", headers=HEADERS, json={"name": name, **project}).json()["id"]
        self.base = f"/api/v1/projects/{self.project_id}/production"

    def call(self, method: str, path: str, status: int = 200, **kwargs):
        response = self.client.request(method, self.base + path, headers=HEADERS, **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content and "json" in response.headers.get("content-type", "") else response

    def add(self, path: Path) -> dict:
        return self.call("POST", "/assets", 201, json={"path": str(path)})

    def timeline(self) -> dict:
        return self.call("POST", "/timelines", 201, json={})

    def save(self, timeline: dict, status: int = 200, **clips_by_track) -> dict:
        body = {key: timeline[key] for key in ("revision", "name", "subtitle_style", "export_settings", "tracks", "chapters") if key in timeline}
        for track in body["tracks"]:
            if track["kind"] in clips_by_track:
                track["clips"] = clips_by_track.pop(track["kind"])
        return self.call("PUT", f"/timelines/{timeline['id']}", status, json=body)

    def render(self, timeline_id: int, timeout: float = 90, **request) -> dict:
        job = self.call("POST", f"/timelines/{timeline_id}/renders", 202, json=request)
        return self.wait(job["id"], timeout)

    def wait(self, job_id: int, timeout: float = 90) -> dict:
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            job = self.call("GET", f"/renders/{job_id}")
            if job["status"] not in ("queued", "running"):
                return job
            time.sleep(0.1)
        raise AssertionError(f"render {job_id} did not finish")

    def output(self, job: dict) -> Path:
        assert job["status"] == "completed", (job["error"], job["diagnostics"])
        return Path(self.call("GET", f"/renders/{job['id']}/location")["path"])


_uid = 0


def clip(kind: str, start_ms: int, duration_ms: int, **fields) -> dict:
    global _uid
    _uid += 1
    return {"uid": f"clip-{_uid:06d}", "kind": kind, "start_ms": start_ms, "duration_ms": duration_ms, **fields}
