"""Phase 6: media assets, timelines, project isolation, and validation."""
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.models import MediaAsset
from app.services.media import MediaError, parse_srt
from tests.production_helpers import HEADERS, Studio, clip, make_media


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media"))


@pytest.fixture
def studio(client):
    return Studio(client)


def _storyboard(client, project_id: int, scenes: int = 2) -> dict:
    board = client.post(f"/api/v1/projects/{project_id}/storyboards", headers=HEADERS, json={"title": "Board"}).json()
    for number in range(scenes):
        client.post(f"/api/v1/storyboards/{board['id']}/scenes?project_id={project_id}", headers=HEADERS, json={"title": f"Scene {number + 1}", "narration_text": "Spoken words.", "description": "What we see"})
    return board


def _narration(client, project_id: int, scene_id: int) -> int:
    from app.db import session
    from app.models import NarrationSegment
    with session.SessionLocal() as db:
        row = NarrationSegment(scene_id=scene_id, segment_number=1, text="Spoken words.", estimated_duration_seconds=2)
        db.add(row)
        db.commit()
        return row.id


def test_import_copies_probes_and_leaves_the_original_alone(studio, media):
    before = media["blue.mp4"].read_bytes()
    image, video, audio, captions = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "tone.mp3", "captions.srt"))
    assert (image["kind"], image["width"], image["height"], image["duration_ms"], image["has_thumbnail"]) == ("image", 640, 360, None, True)
    assert (video["kind"], video["has_audio"], video["details"]) == ("video", True, {"video_codec": "h264", "audio_codec": "aac"})
    assert abs(video["duration_ms"] - 3000) < 50
    assert audio["kind"] == "audio" and abs(audio["duration_ms"] - 4000) < 80
    assert captions["kind"] == "subtitle" and captions["duration_ms"] == 3000
    assert "storage_name" not in json.dumps(image) and str(settings.resolved_media_dir()) not in json.dumps(image)

    assert studio.call("GET", f"/assets/{video['id']}/thumbnail").content[:3] == b"\xff\xd8\xff"
    partial = studio.client.get(f"{studio.base}/assets/{video['id']}/content", headers={**HEADERS, "Range": "bytes=0-99"})
    assert partial.status_code == 206 and len(partial.content) == 100 and partial.headers["content-type"] == "video/mp4"
    assert studio.call("GET", f"/assets/{captions['id']}/cues") == {"adjusted": 0, "cues": [{"start_ms": 500, "end_ms": 1500, "text": "Hello"}, {"start_ms": 2000, "end_ms": 3000, "text": "یہ اردو ہے"}]}

    studio.call("DELETE", f"/assets/{video['id']}", 204)
    assert media["blue.mp4"].read_bytes() == before
    assert len(studio.call("GET", "/assets")) == 3
    assert len(list((settings.resolved_media_dir() / "projects" / str(studio.project_id) / "assets").iterdir())) == 3


@pytest.mark.parametrize("name", ["yellow.webp", "green.jpg", "tone.wav", "tone.aac"])
def test_other_supported_formats_import(studio, media, name):
    asset = studio.add(media[name])
    assert asset["available"] and (asset["kind"] == "image" or abs(asset["duration_ms"] - 4000) < 120)


@pytest.mark.parametrize(("name", "content", "status", "code"), [
    ("notes.txt", b"hello", 422, "unsupported_format"),
    ("fake.png", b"not an image at all", 422, "unreadable_media"),
    ("broken.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\0" * 400, 422, "unreadable_media"),
    ("empty.mp3", b"", 422, "empty_file"),
    # A playlist in disguise must not make FFmpeg open other files.
    ("playlist.mp4", b"#EXTM3U\n#EXTINF:3,\nfile:///C:/Windows/win.ini\n#EXT-X-ENDLIST\n", 422, "unreadable_media"),
    ("list.mp3", b"ffconcat version 1.0\nfile 'other.mp4'\n", 422, "unreadable_media"),
    ("bad.srt", b"1\n00:00:05,000 --> 00:00:02,000\nBackwards\n", 422, "invalid_subtitles"),
    ("latin.srt", "1\n00:00:01,000 --> 00:00:02,000\ncafé\n".encode("cp1252"), 422, "subtitle_encoding"),
])
def test_bad_files_are_rejected_without_leftovers(studio, tmp_path, name, content, status, code):
    path = tmp_path / name
    path.write_bytes(content)
    assert studio.call("POST", "/assets", status, json={"path": str(path)})["detail"]["code"] == code
    assert studio.call("GET", "/assets") == []
    folder = settings.resolved_media_dir() / "projects"
    assert [item for item in folder.rglob("*") if item.is_file()] == []


@pytest.mark.parametrize("path", ["relative.png", "C:/does/not/exist.png", "C:/Windows", "bad\0name.png"])
def test_bad_paths_are_rejected(studio, path):
    assert studio.call("POST", "/assets", 404, json={"path": path})["detail"]["code"] == "file_not_found"


def test_low_disk_space_is_reported_before_copying(studio, media, monkeypatch):
    monkeypatch.setattr("app.services.media.shutil.disk_usage", lambda _: type("Usage", (), {"free": 1024})())
    assert studio.call("POST", "/assets", 507, json={"path": str(media["red.png"])})["detail"]["code"] == "disk_full"


def test_missing_ffmpeg_is_reported(studio, media, monkeypatch, tmp_path):
    engine = studio.call("GET", "/engine")
    assert engine["available"] and engine["version"]
    monkeypatch.setattr(settings, "ffmpeg_dir", str(tmp_path))
    assert studio.call("GET", "/engine")["available"] is False
    assert studio.call("POST", "/assets", 503, json={"path": str(media["red.png"])})["detail"]["code"] == "ffmpeg_missing"


def test_srt_overlaps_are_shortened_and_simultaneous_lines_merged():
    cues, adjusted = parse_srt(b"1\r\n00:00:01,000 --> 00:00:04,000\r\nOne\r\n\r\n2\r\n00:00:03,000 --> 00:00:05,000\r\nTwo\r\n\r\n3\r\n00:00:03,000 --> 00:00:06,000\r\nThree\r\n")
    assert adjusted == 2
    assert cues == [{"start_ms": 1000, "end_ms": 3000, "text": "One"}, {"start_ms": 3000, "end_ms": 6000, "text": "Two\nThree"}]
    with pytest.raises(MediaError):
        parse_srt(b"nothing here")


def test_timeline_round_trip_updates_trims_moves_and_deletes(studio, media):
    image, video, audio = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "tone.mp3"))
    timeline = studio.timeline()
    assert [track["kind"] for track in timeline["tracks"]] == ["visual", "audio", "subtitle"]
    assert [issue["code"] for issue in timeline["issues"]] == ["empty_timeline"]

    first, second = clip("asset", 0, 2000, asset_id=image["id"]), clip("asset", 2000, 2000, asset_id=video["id"], source_in_ms=500, crossfade_ms=400, volume=0.5)
    timeline["tracks"].append({"uid": "visual-extra", "kind": "visual", "name": "Overlay", "hidden": True, "muted": False, "clips": []})
    saved = studio.save(timeline, visual=[second, first], audio=[clip("asset", 100, 3000, asset_id=audio["id"], fade_in_ms=200, fade_out_ms=300)], subtitle=[clip("subtitle", 0, 900, text="Hi")])
    assert saved["revision"] == 2 and saved["duration_ms"] == 4000 and saved["issues"] == []
    assert len(saved["tracks"]) == 4 and saved["tracks"][3]["hidden"] is True
    assert [row["uid"] for row in saved["tracks"][0]["clips"]] == [first["uid"], second["uid"]]
    assert saved == studio.call("GET", f"/timelines/{saved['id']}")

    moved = {**saved["tracks"][0]["clips"][1], "start_ms": 5000, "duration_ms": 1000, "source_in_ms": 1500, "crossfade_ms": 0}
    saved = studio.save(saved, visual=[moved])
    assert [(row["start_ms"], row["duration_ms"], row["source_in_ms"]) for row in saved["tracks"][0]["clips"]] == [(5000, 1000, 1500)]
    assert saved["tracks"][0]["clips"][0]["label"] == "blue.mp4"


def test_stale_saves_are_refused(studio):
    timeline = studio.timeline()
    studio.save(timeline)
    assert studio.save(timeline, 409)["detail"]["code"] == "timeline_changed"


def test_invalid_timelines_are_rejected_and_leave_the_saved_one_intact(studio, media):
    image, video, audio, captions = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "tone.mp3", "captions.srt"))
    good = studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=image["id"])])
    cases = [
        ("clips_overlap", {"visual": [clip("asset", 0, 1000, asset_id=image["id"]), clip("asset", 999, 1000, asset_id=image["id"])]}),
        ("invalid_trim", {"visual": [clip("asset", 0, 2000, asset_id=video["id"], source_in_ms=1500)]}),
        ("wrong_track", {"visual": [clip("asset", 0, 1000, asset_id=audio["id"])]}),
        ("wrong_track", {"audio": [clip("asset", 0, 1000, asset_id=image["id"])]}),
        ("wrong_track", {"visual": [clip("asset", 0, 1000, asset_id=captions["id"])]}),
        ("wrong_track", {"audio": [clip("subtitle", 0, 1000, text="x")]}),
        ("source_not_found", {"visual": [clip("asset", 0, 1000)]}),
        ("source_not_found", {"visual": [clip("geo_scene", 0, 1000, geo_scene_id=99)]}),
        ("invalid_reference", {"subtitle": [clip("subtitle", 0, 1000, text="x", asset_id=image["id"])]}),
        ("invalid_transition", {"audio": [clip("asset", 0, 1000, asset_id=audio["id"], crossfade_ms=100)]}),
        ("invalid_request", {"visual": [clip("asset", 0, 1000, asset_id=image["id"], fade_in_ms=600, fade_out_ms=600)]}),
        ("invalid_request", {"visual": [clip("asset", 0, 1000, asset_id=image["id"], fade_in_ms=100, crossfade_ms=100)]}),
        ("invalid_request", {"visual": [clip("asset", 0, 50, asset_id=image["id"])]}),
        ("invalid_request", {"visual": [clip("asset", -5, 1000, asset_id=image["id"])]}),
        ("invalid_request", {"subtitle": [clip("subtitle", 0, 1000, text="  ")]}),
        ("invalid_request", {"audio": [clip("asset", 0, 1000, asset_id=audio["id"], volume=9)]}),
    ]
    for code, clips in cases:
        response = studio.save(json.loads(json.dumps(good)), 422, **clips)
        assert response["detail"]["code"] == code, (code, response)
        assert isinstance(response["detail"]["message"], str)
    twin = clip("asset", 0, 1000, asset_id=image["id"])
    assert studio.save(json.loads(json.dumps(good)), 422, visual=[twin, {**twin, "start_ms": 5000}])["detail"]["code"] == "duplicate_ids"
    assert studio.call("GET", f"/timelines/{good['id']}") == good


def test_transition_problems_are_reported_and_block_rendering(studio, media):
    image = studio.add(media["red.png"])
    first, second = clip("asset", 0, 1000, asset_id=image["id"]), clip("asset", 1500, 3000, asset_id=image["id"], crossfade_ms=500)
    saved = studio.save(studio.timeline(), visual=[first, second])
    assert [issue["code"] for issue in saved["issues"]] == ["crossfade_gap"] and saved["issues"][0]["clip_uid"] == second["uid"]
    refused = studio.call("POST", f"/timelines/{saved['id']}/renders", 422, json={})
    assert refused["detail"]["code"] == "timeline_not_ready" and "crossfade" in refused["detail"]["message"]
    assert studio.call("GET", "/renders") == []
    saved = studio.save(saved, visual=[first, {**second, "start_ms": 1000, "crossfade_ms": 1200}])
    assert [issue["code"] for issue in saved["issues"]] == ["crossfade_too_long"]
    saved = studio.save(saved, visual=[{**first, "fade_out_ms": 200}, {**second, "start_ms": 1000}])
    assert [issue["code"] for issue in saved["issues"]] == ["crossfade_conflict"]


def test_removing_used_media_needs_confirmation_and_is_reported(studio, media):
    image = studio.add(media["red.png"])
    saved = studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=image["id"], label="red.png")])
    assert studio.call("DELETE", f"/assets/{image['id']}", 409)["detail"]["code"] == "asset_in_use"
    studio.call("DELETE", f"/assets/{image['id']}?force=true", 204)
    after = studio.call("GET", f"/timelines/{saved['id']}")
    assert [issue["code"] for issue in after["issues"]] == ["source_missing"] and "red.png" in after["issues"][0]["message"]
    # An editor opened before the deletion can still save, and the timeline stays usable.
    assert studio.save(saved)["tracks"][0]["clips"][0]["asset_id"] is None


def test_missing_media_file_is_detected(studio, media):
    image = studio.add(media["red.png"])
    saved = studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=image["id"])])
    from app.db import session
    with session.SessionLocal() as db:
        name = db.get(MediaAsset, image["id"]).storage_name
    (settings.resolved_media_dir() / "projects" / str(studio.project_id) / "assets" / name).unlink()
    assert studio.call("GET", "/assets")[0]["available"] is False
    assert [issue["code"] for issue in studio.call("GET", f"/timelines/{saved['id']}")["issues"]] == ["media_missing"]
    assert studio.call("GET", f"/assets/{image['id']}/content", 404)["detail"]["code"] == "media_missing"
    assert studio.call("POST", f"/timelines/{saved['id']}/renders", 422, json={})["detail"]["code"] == "timeline_not_ready"


def test_storyboard_map_and_narration_sources_are_referenced_not_copied(studio, client):
    board = _storyboard(client, studio.project_id)
    scenes = studio.call("GET", "/sources")["storyboards"][0]["scenes"]
    geo = client.post(f"/api/v1/geo/projects/{studio.project_id}/scenes", headers=HEADERS, json={"name": "Danube", "center_lat": 45, "center_lon": 25, "zoom": 4, "storyboard_scene_id": scenes[0]["id"]}).json()
    segment = _narration(client, studio.project_id, scenes[0]["id"])
    sources = studio.call("GET", "/sources")
    assert [scene["title"] for scene in sources["storyboards"][0]["scenes"]] == ["Scene 1", "Scene 2"]
    assert sources["storyboards"][0]["scenes"][0]["geo_scenes"] == [{"id": geo["id"], "name": "Danube"}]
    assert sources["storyboards"][0]["scenes"][0]["narration"][0]["id"] == segment

    saved = studio.save(
        studio.timeline(),
        visual=[clip("storyboard_scene", 0, 1000, storyboard_scene_id=scenes[0]["id"]), clip("storyboard_scene", 1000, 1000, storyboard_scene_id=scenes[1]["id"]), clip("geo_scene", 2000, 1000, geo_scene_id=geo["id"])],
        audio=[clip("narration", 0, 2000, narration_segment_id=segment, text="ignored")],
    )
    visual, audio = saved["tracks"][0]["clips"], saved["tracks"][1]["clips"]
    assert [row["label"] for row in visual] == ["Scene 1", "Scene 2", "Danube"]
    assert audio[0]["text"] == "Spoken words." and [issue["code"] for issue in saved["issues"]] == ["narration_silent"]
    after = client.get(f"/api/v1/scripts/{board['script_id']}/storyboards", headers=HEADERS).json()[0]
    assert [(scene["title"], scene["duration_seconds"]) for scene in after["scenes"]] == [("Scene 1", 20), ("Scene 2", 20)]
    assert client.get(f"/api/v1/geo/scenes/{geo['id']}?project_id={studio.project_id}", headers=HEADERS).json()["updated_at"] == geo["updated_at"]
    for path in (f"/stills/geo/{geo['id']}", f"/stills/storyboard/{scenes[0]['id']}", f"/stills/storyboard/{scenes[1]['id']}"):
        assert studio.call("GET", path).content[:4] == b"\x89PNG"
    assert studio.call("GET", f"/stills/geo/{geo['id']}").content == studio.call("GET", f"/stills/storyboard/{scenes[0]['id']}").content


def test_projects_cannot_reach_each_other(studio, client, media):
    image = studio.add(media["red.png"])
    saved = studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=image["id"])])
    _storyboard(client, studio.project_id, 1)
    scene = studio.call("GET", "/sources")["storyboards"][0]["scenes"][0]
    segment = _narration(client, studio.project_id, scene["id"])
    geo = client.post(f"/api/v1/geo/projects/{studio.project_id}/scenes", headers=HEADERS, json={"name": "Mine"}).json()

    other = Studio(client, "Other")
    assert other.call("GET", "/assets") == [] and other.call("GET", "/timelines") == [] and other.call("GET", "/sources") == {"storyboards": [], "geo_scenes": []}
    for method, path in (("GET", f"/timelines/{saved['id']}"), ("DELETE", f"/timelines/{saved['id']}"), ("DELETE", f"/assets/{image['id']}?force=true"), ("GET", f"/assets/{image['id']}/content"), ("GET", f"/assets/{image['id']}/thumbnail"), ("GET", f"/stills/geo/{geo['id']}"), ("GET", f"/stills/storyboard/{scene['id']}")):
        other.call(method, path, 404)
    other.call("POST", f"/timelines/{saved['id']}/renders", 404, json={})
    other.call("PUT", f"/timelines/{saved['id']}", 404, json={key: saved[key] for key in ("revision", "name", "subtitle_style", "export_settings", "tracks")})
    mine = other.timeline()
    for clips in ({"visual": [clip("asset", 0, 1000, asset_id=image["id"])]}, {"visual": [clip("storyboard_scene", 0, 1000, storyboard_scene_id=scene["id"])]}, {"visual": [clip("geo_scene", 0, 1000, geo_scene_id=geo["id"])]}, {"audio": [clip("narration", 0, 1000, narration_segment_id=segment)]}):
        assert other.save(json.loads(json.dumps(mine)), 422, **clips)["detail"]["code"] == "source_not_found"
    # Reusing another timeline's clip ID creates an independent clip.
    own = other.add(media["green.jpg"])
    other.save(mine, visual=[{**saved["tracks"][0]["clips"][0], "asset_id": own["id"]}])
    assert studio.call("GET", f"/timelines/{saved['id']}") == saved
    assert client.get(f"{studio.base}/assets").status_code == 401


def test_deleting_a_project_removes_only_its_managed_media(studio, client, media):
    other = Studio(client, "Keep")
    kept = other.add(media["red.png"])
    studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=studio.add(media["red.png"])["id"])])
    folder = settings.resolved_media_dir() / "projects"
    assert (folder / str(studio.project_id)).is_dir()
    assert client.delete(f"/api/v1/projects/{studio.project_id}", headers=HEADERS).status_code == 204
    assert not (folder / str(studio.project_id)).exists() and media["red.png"].exists()
    assert other.call("GET", "/assets")[0] == kept


def test_media_folder_can_be_moved_to_another_drive(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    assert settings.resolved_media_dir() == Path(tmp_path / "media")
    monkeypatch.setattr(settings, "media_dir", str(tmp_path / "elsewhere"))
    assert settings.resolved_media_dir() == tmp_path / "elsewhere"
