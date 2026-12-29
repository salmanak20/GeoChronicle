"""Phase 6: real FFmpeg renders, checked by looking at and listening to the output."""
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db import session
from app.main import app
from app.models import RenderJob
from app.services import render
from app.services.media import MediaError
from tests.production_helpers import HEADERS, Studio, clip, is_colour, loudness, make_media, pixel

RED, GREEN, BLUE, MAGENTA, YELLOW, BLACK = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 0, 255), (255, 255, 0), (0, 0, 0)
FAST = {"resolution": "720p", "fps": 30, "quality": "draft"}


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media"))


@pytest.fixture
def studio(client):
    return Studio(client)


def _timeline(studio, **settings_):
    timeline = studio.timeline()
    timeline["export_settings"] = {**FAST, **settings_}
    return timeline


def test_full_render_contains_every_picture_sound_transition_and_subtitle(studio, client, media):
    red, blue, tone = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "tone.mp3"))
    client.post(f"/api/v1/projects/{studio.project_id}/storyboards", headers=HEADERS, json={"title": "Board"})
    board = studio.call("GET", "/sources")["storyboards"][0]
    client.post(f"/api/v1/storyboards/{board['id']}/scenes?project_id={studio.project_id}", headers=HEADERS, json={"title": "تقسیم", "narration_text": "", "description": "Card"})
    scene = studio.call("GET", "/sources")["storyboards"][0]["scenes"][0]
    geo = client.post(f"/api/v1/geo/projects/{studio.project_id}/scenes", headers=HEADERS, json={"name": "Map", "center_lat": 20, "center_lon": 78, "zoom": 5}).json()
    saved = studio.save(
        _timeline(studio),
        visual=[
            clip("asset", 0, 2000, asset_id=red["id"], fade_in_ms=1000),
            clip("asset", 2000, 2000, asset_id=blue["id"], source_in_ms=1000, crossfade_ms=1000),
            clip("storyboard_scene", 4000, 1000, storyboard_scene_id=scene["id"]),
            clip("geo_scene", 5000, 2000, geo_scene_id=geo["id"], fade_out_ms=1000),
        ],
        audio=[clip("asset", 4000, 2000, asset_id=tone["id"], source_in_ms=500, volume=0.5, fade_out_ms=1000)],
        subtitle=[clip("subtitle", 500, 1000, text="{\\an8}یہ اردو ہے, 100%"), clip("subtitle", 6200, 600, text="End")],
    )
    job = studio.render(saved["id"])
    path = studio.output(job)
    assert job["progress"] == 100 and job["finished_at"] and job["error"] is None
    assert job["output"] | {"size_bytes": 0} == {"width": 1280, "height": 720, "fps": 30, "frames": 210, "duration_ms": job["output"]["duration_ms"], "size_bytes": 0, "video_codec": "h264", "audio_codec": "aac"}
    assert abs(job["output"]["duration_ms"] - 7000) < 60

    assert is_colour(pixel(path, 0), BLACK) and is_colour(pixel(path, 0.5), (128, 0, 0), 20) and is_colour(pixel(path, 1.5, 0.5, 0.3), RED)
    assert is_colour(pixel(path, 1.95), RED), "the crossfade must not begin before the second clip"
    assert is_colour(pixel(path, 2.5), (128, 0, 128), 22), "halfway through, both clips are equally visible"
    assert is_colour(pixel(path, 3.1), BLUE)
    assert is_colour(pixel(path, 3.45), BLUE) and is_colour(pixel(path, 3.6), MAGENTA), "video frames stay in sync with the trim"
    assert is_colour(pixel(path, 4.5, 0.02, 0.02), (0x14, 0x15, 0x13), 5)
    assert is_colour(pixel(path, 5.5), (0x25, 0x35, 0x32), 6), "the map shows land at its centre"
    assert is_colour(pixel(path, 6.96, 0.5, 0.5), BLACK, 10)

    def subtitle_ink(second):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(path), "-frames:v", "1", "-vf", "crop=iw:ih*0.14:0:ih*0.84,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return sum(value > 200 for value in raw)
    assert subtitle_ink(1.0) > 300 and subtitle_ink(1.7) == 0 and subtitle_ink(0.3) == 0

    assert loudness(path, 2.2, 0.6, 1000) > -40, "the video clip keeps its own sound"
    assert loudness(path, 0.2, 1.5) < -70 and loudness(path, 4.1, 0.8, 440) > -45
    assert loudness(path, 5.9, 0.1, 440) < loudness(path, 4.5, 0.1, 440) - 10, "the fade out lowers the level"
    assert loudness(path, 6.2, 0.7) < -70

    assert client.get(f"{studio.base}/renders/{job['id']}/content", headers={**HEADERS, "Range": "bytes=0-9"}).status_code == 206
    assert not list((settings.resolved_media_dir() / "work").glob("*"))
    assert str(settings.resolved_media_dir()) not in str(studio.call("GET", "/renders"))


def test_many_clips_are_rendered_in_chunks_without_losing_a_frame(studio, media):
    red, green, blue = (studio.add(media[name]) for name in ("red.png", "green.jpg", "blue.mp4"))
    order, clips = [red, green, blue], []
    for index in range(21):
        fade = {"crossfade_ms": 200} if index % 4 == 3 else {}
        clips.append(clip("asset", index * 500, 500, asset_id=order[index % 3]["id"], fit="cover", **fade))
    saved = studio.save(_timeline(studio, fps=25), visual=clips)
    with session.SessionLocal() as db:
        from app.models import ProductionTimeline
        from app.schemas.production import RenderRequest
        plan = render.build_plan(db.get(ProductionTimeline, saved["id"]), RenderRequest(), db)
    chunks = render.split_chunks(plan)
    assert len(chunks) > 2 and chunks[0][0] == 0 and chunks[-1][1] == plan.frames and all(a[1] == b[0] for a, b in zip(chunks, chunks[1:]))
    path = studio.output(studio.render(saved["id"]))
    for index in range(21):
        assert is_colour(pixel(path, index * 0.5 + 0.38), (RED, GREEN, BLUE)[index % 3]), index
        if index % 4 != 3:
            assert is_colour(pixel(path, index * 0.5), (RED, GREEN, BLUE)[index % 3]), f"first frame of clip {index}"


def test_layers_fit_visibility_and_crossfade_past_the_end_of_a_video(studio, media):
    red, green, blue = (studio.add(media[name]) for name in ("red.png", "green.jpg", "blue.mp4"))
    timeline = _timeline(studio, fps=24)
    timeline["tracks"].insert(1, {"uid": "visual-over", "kind": "visual", "name": "Overlay", "hidden": False, "muted": False, "clips": [clip("asset", 0, 1000, asset_id=green["id"], fade_out_ms=500)]})
    timeline["tracks"][0]["clips"] = [clip("asset", 0, 3000, asset_id=blue["id"]), clip("asset", 3000, 1000, asset_id=red["id"], crossfade_ms=1000), clip("asset", 4000, 1000, asset_id=green["id"])]
    saved = studio.save(timeline)
    path = studio.output(studio.render(saved["id"]))
    assert is_colour(pixel(path, 0.2), GREEN) and is_colour(pixel(path, 0.2, 0.05), BLUE), "a square overlay leaves the sides visible"
    assert is_colour(pixel(path, 0.75), (0, 128, 128), 24) and is_colour(pixel(path, 1.5), BLUE)
    assert is_colour(pixel(path, 3.5), (255, 0, 128), 22), "the finished video holds its last frame under the crossfade"
    assert is_colour(pixel(path, 4.5), GREEN) and is_colour(pixel(path, 4.5, 0.05), BLACK), "contain letterboxes with black"

    saved["tracks"][1]["hidden"] = True
    saved["tracks"][0]["clips"][2]["fit"] = "cover"
    path = studio.output(studio.render(studio.save(saved)["id"]))
    assert is_colour(pixel(path, 0.2), BLUE) and is_colour(pixel(path, 4.5, 0.05), GREEN)


def test_audio_position_mute_and_narration_recording(studio, client, media):
    red, tone, video = (studio.add(media[name]) for name in ("yellow.webp", "tone.wav", "blue.mp4"))
    from tests.test_production_api import _narration, _storyboard
    _storyboard(client, studio.project_id, 1)
    segment = _narration(client, studio.project_id, studio.call("GET", "/sources")["storyboards"][0]["scenes"][0]["id"])
    timeline = _timeline(studio)
    timeline["tracks"].append({"uid": "audio-muted", "kind": "audio", "name": "Muted", "hidden": False, "muted": True, "clips": [clip("asset", 0, 3000, asset_id=tone["id"])]})
    timeline["tracks"].append({"uid": "audio-extra", "kind": "audio", "name": "Two", "hidden": False, "muted": False, "clips": [clip("asset", 0, 500, asset_id=tone["id"], muted=True), clip("asset", 2000, 500, asset_id=video["id"])]})
    saved = studio.save(timeline, visual=[clip("asset", 0, 3000, asset_id=red["id"])], audio=[clip("narration", 1000, 1000, narration_segment_id=segment, asset_id=tone["id"], source_in_ms=1000)])
    assert saved["issues"] == []
    path = studio.output(studio.render(saved["id"]))
    assert is_colour(pixel(path, 1), YELLOW)
    assert loudness(path, 0, 0.97) < -70 and loudness(path, 1.03, 0.9, 440) > -40 and loudness(path, 2.1, 0.35, 1000) > -40 and loudness(path, 2.6, 0.35) < -65


@pytest.mark.parametrize(("aspect", "size"), [("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("4:3", (1440, 1080)), ("16:9", (1920, 1080))])
def test_1080p_follows_the_project_shape(client, media, aspect, size):
    studio = Studio(client, aspect, aspect_ratio=aspect)
    saved = studio.save(_timeline(studio, resolution="1080p"), visual=[clip("asset", 0, 300, asset_id=studio.add(media["red.png"])["id"], fit="cover")])
    output = studio.render(saved["id"])["output"]
    assert (output["width"], output["height"], output["frames"]) == (*size, 9)


def test_preview_renders_only_the_chosen_range_and_old_previews_are_removed(studio, media):
    red, blue, tone = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "tone.wav"))
    saved = studio.save(_timeline(studio), visual=[clip("asset", 0, 2000, asset_id=red["id"]), clip("asset", 2000, 2500, asset_id=blue["id"], crossfade_ms=1000)], audio=[clip("asset", 2500, 1000, asset_id=tone["id"])])
    job = studio.render(saved["id"], kind="preview", start_ms=2500, end_ms=3500)
    path = studio.output(job)
    assert (job["output"]["width"], job["output"]["height"], job["output"]["frames"]) == (854, 480, 30) and job["settings"]["start_ms"] == 2500
    assert is_colour(pixel(path, 0), (128, 0, 128), 24) and is_colour(pixel(path, 0.8), BLUE)
    assert loudness(path, 0.05, 0.8, 440) > -40
    for _ in range(3):
        studio.output(studio.render(saved["id"], kind="preview", start_ms=0, end_ms=200))
    assert len(studio.call("GET", "/renders")) == 3 and not path.exists()
    assert studio.call("POST", f"/timelines/{saved['id']}/renders", 422, json={"kind": "preview", "start_ms": 9000})["detail"]["code"] == "invalid_range"


def _slow_render(studio, media):
    saved = studio.save(_timeline(studio, resolution="1080p", quality="high"), visual=[clip("asset", 0, 600_000, asset_id=studio.add(media["red.png"])["id"])])
    job = studio.call("POST", f"/timelines/{saved['id']}/renders", 202, json={})
    until = time.monotonic() + 30
    while studio.call("GET", f"/renders/{job['id']}")["progress"] <= 5 and time.monotonic() < until:
        time.sleep(0.05)
    running = studio.call("GET", f"/renders/{job['id']}")
    assert running["status"] == "running" and 5 < running["progress"] < 85 and running["stage"] == "Rendering video"
    return saved, running, render.manager._runs[job["id"]][0].process


def test_cancelling_stops_ffmpeg_cleans_up_and_allows_another_render(studio, media):
    saved, job, process = _slow_render(studio, media)
    assert process.poll() is None
    assert studio.call("POST", f"/timelines/{saved['id']}/renders", 409, json={})["detail"]["code"] == "render_in_progress"
    assert studio.call("DELETE", f"/renders/{job['id']}", 409) and studio.call("DELETE", f"/assets/{saved['tracks'][0]['clips'][0]['asset_id']}?force=true", 409)
    assert studio.call("GET", "/timelines"), "the API stays responsive while rendering"
    cancelled = studio.call("POST", f"/renders/{job['id']}/cancel")
    assert cancelled["status"] == "cancelled" and process.poll() is not None
    assert not (settings.resolved_media_dir() / "work" / f"job-{job['id']}").exists() and not list(render.renders_dir(studio.project_id).glob("*"))
    assert studio.call("POST", f"/renders/{job['id']}/cancel")["status"] == "cancelled"
    assert studio.call("GET", "/assets")[0]["available"], "source media survives"
    saved = studio.save(saved, visual=[{**saved["tracks"][0]["clips"][0], "duration_ms": 300}])
    studio.output(studio.render(saved["id"]))


def test_deleting_a_project_mid_render_stops_it(studio, client, media):
    _, _, process = _slow_render(studio, media)
    assert client.delete(f"/api/v1/projects/{studio.project_id}", headers=HEADERS).status_code == 204
    assert process.poll() is not None and not (settings.resolved_media_dir() / "projects" / str(studio.project_id)).exists()


def test_a_queued_render_can_be_cancelled_behind_another(studio, client, media):
    _, first, process = _slow_render(studio, media)
    other = Studio(client, "Other")
    saved = other.save(_timeline(other), visual=[clip("asset", 0, 300, asset_id=other.add(media["red.png"])["id"])])
    queued = other.call("POST", f"/timelines/{saved['id']}/renders", 202, json={})
    assert queued["status"] == "queued"
    canceller = threading.Thread(target=lambda: render.manager.cancel(queued["id"], wait=0.1))
    canceller.start()
    canceller.join()
    studio.call("POST", f"/renders/{first['id']}/cancel")
    assert other.wait(queued["id"])["status"] == "cancelled" and process.poll() is not None


def test_a_failed_render_explains_itself_and_can_be_retried(studio, media, monkeypatch):
    saved = studio.save(_timeline(studio), visual=[clip("asset", 0, 300, asset_id=studio.add(media["red.png"])["id"])])
    with monkeypatch.context() as broken:
        broken.setitem(render.QUALITY, "draft", ("no-such-preset", "28"))
        job = studio.render(saved["id"])
    assert job["status"] == "failed" and "FFmpeg stopped while rendering video" in job["error"] and "no-such-preset" in job["diagnostics"]
    assert str(settings.resolved_media_dir()) not in job["diagnostics"] and job["available"] is False
    studio.output(studio.render(saved["id"]))
    assert [row["status"] for row in studio.call("GET", "/renders")] == ["completed", "failed"]


def test_ffmpeg_ends_with_the_backend_even_if_it_is_killed():
    script = (
        "import subprocess, sys, time\n"
        "from app.services.media import bind_to_backend_lifetime, find_tool\n"
        "p = subprocess.Popen([find_tool('ffmpeg'), '-v', 'quiet', '-re', '-f', 'lavfi', '-i', 'color=s=64x64', '-f', 'null', '-'], stdin=subprocess.DEVNULL)\n"
        "bind_to_backend_lifetime(p)\nprint(p.pid, flush=True)\ntime.sleep(60)\n"
    )
    backend = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True, cwd=Path(__file__).parents[1])
    pid = backend.stdout.readline().strip()

    def alive():
        return pid in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    assert alive()
    backend.kill()
    until = time.monotonic() + 10
    while alive() and time.monotonic() < until:
        time.sleep(0.1)
    assert not alive()


def test_closing_the_app_stops_a_running_render(tmp_path, monkeypatch, media):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 'close.db').as_posix()}")
    monkeypatch.setattr(settings, "auth_token", "test-only-token")
    with TestClient(app) as client:
        _, job, process = _slow_render(Studio(client), media)
        started = time.monotonic()
    assert process.poll() is not None and time.monotonic() - started < 4
    with TestClient(app) as client:
        again = client.get(f"/api/v1/projects/1/production/renders/{job['id']}", headers=HEADERS).json()
    assert again["status"] == "cancelled"


def test_output_verification_rejects_a_truncated_file(tmp_path, media):
    plan = render.Plan(640, 360, 30, "draft", 0, 90)
    assert render.verify_output(media["blue.mp4"], plan)["frames"] == 90
    cut = tmp_path / "cut.mp4"
    cut.write_bytes(media["blue.mp4"].read_bytes()[:4000])
    with pytest.raises(MediaError):
        render.verify_output(cut, plan)
    with pytest.raises(MediaError):
        render.verify_output(media["blue.mp4"], render.Plan(640, 360, 30, "draft", 0, 120))


def test_interrupted_renders_are_marked_after_a_restart(studio, media):
    saved = studio.timeline()
    with session.SessionLocal() as db:
        db.add(RenderJob(project_id=studio.project_id, timeline_id=saved["id"], kind="final", status="running", stage="Rendering video", settings={}))
        db.commit()
        render.recover_interrupted_jobs(db)
    job = studio.call("GET", "/renders")[0]
    assert job["status"] == "failed" and "interrupted" in job["error"]


def test_subtitle_text_cannot_inject_markup():
    from app.services.graphics import ass_text
    assert ass_text("{\\pos(0,0)}a\\Nb\nc\x00") == "\\{\\\u2060pos(0,0)\\}a\\\u2060Nb\\Nc"
