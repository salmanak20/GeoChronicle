"""Phase 7: storage, validation, and migration of effects, text, track settings, and chapters."""
import json

import pytest

from tests.production_helpers import HEADERS, Studio, clip, make_media


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media"))


@pytest.fixture
def studio(client):
    return Studio(client)


def test_everything_new_survives_saving_and_reloading(studio, media):
    image, audio = studio.add(media["red.png"]), studio.add(media["tone.wav"])
    effects = {
        "placement": {"scale": 1.2, "x": -5.5, "y": 10}, "move_to": {"scale": 2, "x": 0, "y": 0}, "easing": "linear", "opacity": 0.75,
        "brightness": 10, "contrast": -20, "saturation": 30, "temperature": -40, "look": "sepia", "transition": "dissolve",
    }
    style = {
        "preset": "history", "font": "Georgia", "size": 50, "detail_size": 70, "color": "#abcdef", "bold": True, "italic": True, "align": "left", "anchor": "bottom", "x": 12.5, "y": 80, "width": 60,
        "background": "box", "background_color": "#112233", "background_opacity": 0.4, "history": {"start": -300, "end": 400, "from_year": -44, "to_year": 14},
    }
    timeline = studio.timeline()
    timeline["chapters"] = [{"uid": "chapter-1", "title": "Origins", "start_ms": 0}]
    timeline["tracks"][1] |= {"locked": True, "volume": 0.4, "role": "music", "duck": True}
    timeline["tracks"].insert(1, {"uid": "visual-text", "kind": "visual", "name": "Titles", "clips": [clip("text", 0, 900, text="Rome\nFrom republic to empire", label="Rome", text_style=style)]})
    saved = studio.save(timeline, visual=[clip("asset", 0, 2000, asset_id=image["id"], effects=effects)], audio=[clip("asset", 0, 2000, asset_id=audio["id"])])
    assert saved["tracks"][0]["clips"][0]["effects"] == effects and saved["tracks"][0]["clips"][0]["text_style"] is None
    assert saved["tracks"][1]["clips"][0]["text_style"] == style and saved["tracks"][1]["clips"][0]["text"] == "Rome\nFrom republic to empire"
    assert {key: saved["tracks"][2][key] for key in ("locked", "volume", "role", "duck")} == {"locked": True, "volume": 0.4, "role": "music", "duck": True}
    assert saved["chapters"] == timeline["chapters"] and saved["issues"] == []
    assert studio.call("GET", f"/timelines/{saved['id']}") == saved
    assert studio.save(json.loads(json.dumps(saved))) | {"revision": 0, "updated_at": ""} == saved | {"revision": 0, "updated_at": ""}


def test_a_phase_6_document_is_still_accepted_and_gets_defaults(studio, media):
    image = studio.add(media["red.png"])
    timeline = studio.timeline()
    del timeline["chapters"]
    for track in timeline["tracks"]:
        for key in ("locked", "volume", "role", "duck"):
            del track[key]
    saved = studio.save(timeline, visual=[clip("asset", 0, 1000, asset_id=image["id"])])
    first = saved["tracks"][0]
    assert (first["locked"], first["volume"], first["role"], first["duck"], saved["chapters"]) == (False, 1, "standard", False, [])
    assert first["clips"][0]["effects"]["placement"] == {"scale": 1, "x": 0, "y": 0} and first["clips"][0]["effects"]["move_to"] is None


def test_invalid_effects_text_and_chapters_are_rejected(studio, media):
    image, audio = studio.add(media["red.png"]), studio.add(media["tone.wav"])
    good = studio.save(studio.timeline(), visual=[clip("asset", 0, 1000, asset_id=image["id"])])

    def picture(**effects):
        return {"visual": [clip("asset", 0, 1000, asset_id=image["id"], effects=effects)]}

    def text(content="Title", **style):
        return {"visual": [clip("text", 0, 1000, text=content, text_style=style)]}
    years = {"start": 1900, "end": 2000, "from_year": 1910, "to_year": 1920}
    cases = [
        ("invalid_request", picture(placement={"scale": 9})), ("invalid_request", picture(placement={"x": 101})), ("invalid_request", picture(brightness=500)),
        ("invalid_request", picture(look="neon")), ("invalid_request", picture(transition="wipe")), ("invalid_request", picture(filter="movie=x")), ("invalid_request", picture(opacity=2)),
        ("invalid_effects", {"audio": [clip("asset", 0, 1000, asset_id=audio["id"], effects={"brightness": 5})]}),
        ("invalid_request", text("   ")), ("invalid_request", text("x" * 1001)), ("invalid_request", text(size=2)), ("invalid_request", text(color="red")),
        ("invalid_request", text(font="Arial,1,&H00")), ("invalid_request", text(font="Arial{\\b1}")), ("invalid_request", text(font="@Vertical")), ("invalid_request", text(font="")),
        ("invalid_request", text(preset="history")), ("invalid_request", text(history=years)),
        ("invalid_request", text(preset="history", history={**years, "end": 1800})), ("invalid_request", text(preset="history", history={**years, "to_year": 2010})), ("invalid_request", text(preset="history", history={**years, "start": 0})),
        ("invalid_request", {"visual": [clip("asset", 0, 1000, asset_id=image["id"], text_style={})]}),
        ("wrong_track", {"audio": [clip("text", 0, 1000, text="x")]}), ("wrong_track", {"subtitle": [clip("text", 0, 1000, text="x")]}),
        ("invalid_reference", {"visual": [clip("text", 0, 1000, text="x", asset_id=image["id"])]}),
    ]
    for code, clips in cases:
        response = studio.save(json.loads(json.dumps(good)), 422, **clips)
        assert response["detail"]["code"] == code, (code, clips, response)
        assert isinstance(response["detail"]["message"], str)
    chapter = {"uid": "chapter-1", "title": "One", "start_ms": 0}
    for code, chapters in (("duplicate_ids", [chapter, chapter]), ("invalid_request", [{**chapter, "title": " "}]), ("invalid_request", [{**chapter, "start_ms": -1}])):
        assert studio.save({**json.loads(json.dumps(good)), "chapters": chapters}, 422)["detail"]["code"] == code
    broken = json.loads(json.dumps(good))
    broken["tracks"][1]["volume"] = 5
    assert studio.save(broken, 422)["detail"]["code"] == "invalid_request"
    assert studio.call("GET", f"/timelines/{good['id']}") == good


def test_a_missing_font_is_a_warning(studio):
    saved = studio.save(studio.timeline(), visual=[clip("text", 0, 500, text="Title", text_style={"font": "No Such Font 123"}), clip("text", 500, 500, text="Title", text_style={"font": "segoe ui"})])
    assert [(issue["severity"], issue["code"]) for issue in saved["issues"]] == [("warning", "font_missing")]
    assert studio.render(saved["id"], kind="preview")["status"] == "completed"


def test_installed_fonts_are_listed_with_their_line_height(studio, client):
    fonts = {row["name"]: row["line_height"] for row in studio.call("GET", "/fonts")}
    assert fonts["Segoe UI"] == pytest.approx(1.33, abs=0.01) and 1 < fonts["Arial"] < 1.3
    assert not any(name.startswith("@") or "," in name for name in fonts)
    assert client.get(f"{studio.base}/fonts").status_code == 401 and client.get("/api/v1/projects/999/production/fonts", headers=HEADERS).status_code == 404


def test_migration_keeps_phase_6_timelines_in_both_directions(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from app.core.config import settings
    url = f"sqlite:///{(tmp_path / 'phase6.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    config, engine = Config("alembic.ini"), create_engine(url)
    command.upgrade(config, "0010_video_production")
    with engine.begin() as db:
        db.execute(text("INSERT INTO projects (id, name, status) VALUES (1, 'Film', 'draft')"))
        db.execute(text("INSERT INTO production_timelines (id, project_id, name, subtitle_style, export_settings) VALUES (1, 1, 'Main', '{}', '{}')"))
        db.execute(text("INSERT INTO timeline_tracks (timeline_id, uid, kind, name, position, muted) VALUES (1, 'visual-main', 'visual', 'Video 1', 0, 1), (1, 'subtitle-main', 'subtitle', 'Subtitles', 1, 0)"))
        db.execute(text("INSERT INTO timeline_clips (timeline_id, uid, track_uid, kind, label, text, start_ms, duration_ms, volume, crossfade_ms, fit) VALUES (1, 'clip-0001', 'visual-main', 'geo_scene', 'Map', '', 0, 2000, 0.5, 0, 'cover'), (1, 'clip-0002', 'subtitle-main', 'subtitle', '', 'سلام', 100, 900, 1, 0, 'contain')"))
    rows = "SELECT uid, track_uid, kind, label, text, start_ms, duration_ms, volume, fit FROM timeline_clips ORDER BY uid"
    with engine.connect() as db:
        before = db.execute(text(rows)).all()

    command.upgrade(config, "head")
    with engine.begin() as db:
        assert db.execute(text(rows)).all() == before
        assert db.execute(text("SELECT effects, text_style FROM timeline_clips WHERE uid = 'clip-0001'")).one() == (None, None)
        assert db.execute(text("SELECT muted, locked, volume, role, duck FROM timeline_tracks WHERE uid = 'visual-main'")).one() == (1, 0, 1, "standard", 0)
        assert {row[1] for row in db.execute(text("PRAGMA index_list(timeline_clips)"))} >= {f"ix_timeline_clips_{name}" for name in ("asset_id", "storyboard_scene_id", "geo_scene_id", "narration_segment_id")}
        db.execute(text("PRAGMA foreign_keys=ON"))
        db.execute(text("INSERT INTO timeline_clips (timeline_id, uid, track_uid, kind, text, start_ms, duration_ms) VALUES (1, 'clip-0003', 'visual-main', 'text', 'Title', 3000, 500)"))
    command.check(config)

    command.downgrade(config, "0010_video_production")
    with engine.connect() as db:
        assert db.execute(text(rows)).all() == before
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []
    command.upgrade(config, "head")
    with engine.begin() as db:
        assert db.execute(text(rows)).all() == before
        db.execute(text("PRAGMA foreign_keys=ON"))
        db.execute(text("DELETE FROM projects WHERE id = 1"))
        assert db.execute(text("SELECT count(*) FROM timeline_clips")).scalar_one() == 0
