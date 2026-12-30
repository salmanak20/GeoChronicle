"""Timeline templates: the built-in ones, custom ones, files, and the projects they create."""
import copy
import json

import pytest

from app.db import session as db_session
from app.models import GeoScene, MediaAsset, ProductionTimeline, Project, TimelineTemplate
from app.services import timeline as timelines
from production_helpers import HEADERS, Studio, clip, make_media

NAMES = ["Historical Documentary", "Geopolitical Analysis", "Country Profile", "Historical Timeline", "Border Changes", "Conflict History", "Geographic Explainer", "News Analysis"]


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media"))


@pytest.fixture
def api(client):
    def call(method, path, status=200, **kwargs):
        response = client.request(method, f"/api/v1{path}", headers=HEADERS, **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    return call


def counts():
    with db_session.SessionLocal() as db:
        return [db.query(model).count() for model in (Project, ProductionTimeline, GeoScene, TimelineTemplate, MediaAsset)]


def test_the_eight_built_in_templates_describe_complete_setups(api):
    rows = api("GET", "/templates")
    assert [row["name"] for row in rows] == NAMES and all(row["built_in"] and row["description"] for row in rows)
    looks = set()
    for row in rows:
        full = api("GET", f"/templates/{row['id']}")["document"]
        roles = [track["role"] for track in full["tracks"]]
        assert "narration" in roles and any(track["role"] == "music" and track["duck"] for track in full["tracks"])
        assert set(full["defaults"]["text_styles"]) == {"title", "heading", "lower_third", "location", "date", "caption", "history"}
        assert len(row["chapters"]) >= 4 and row["maps"] >= 1 and any(item["camera"] for item in full["maps"])
        looks.add((full["defaults"]["text_styles"]["title"]["font"], full["defaults"]["text_styles"]["title"]["background_color"]))
    assert len(looks) == 8
    assert {row["aspect_ratio"] for row in rows} == {"16:9", "9:16"} and {row["fps"] for row in rows} == {24, 25, 30}


def test_every_built_in_template_makes_a_project_that_can_be_rendered(api, client):
    for row in api("GET", "/templates"):
        made = api("POST", f"/templates/{row['id']}/projects", 201, json={"name": "The Silk Road", "topic": "Trade across Asia"})
        project, timeline = made["project"], api("GET", f"/projects/{made['project']['id']}/production/timelines/{made['timeline_id']}")
        assert project["aspect_ratio"] == row["aspect_ratio"] and project["status"] == "draft"
        assert [issue for issue in timeline["issues"] if issue["severity"] == "error"] == [], row["name"]
        assert [track["name"] for track in timeline["tracks"]] == row["tracks"] and [chapter["title"] for chapter in timeline["chapters"]] == row["chapters"]
        texts = [item["text"] for track in timeline["tracks"] for item in track["clips"] if item["kind"] == "text"]
        assert any(text.startswith("The Silk Road") for text in texts) and not any("{" in text for text in texts)
        assert not any(item["asset_id"] for track in timeline["tracks"] for item in track["clips"]) and timeline["defaults"]["picture_ms"] >= 500
        with db_session.SessionLocal() as db:
            from app.schemas.production import RenderRequest
            from app.services.render import build_plan
            plan = build_plan(db.get(ProductionTimeline, made["timeline_id"]), RenderRequest(), db)
            assert plan.frames == round(row["duration_ms"] * row["fps"] / 1000) and len(plan.chapters) == len(row["chapters"])
    assert counts()[4] == 0


def test_a_project_from_a_template_renders_its_opening(api, client):
    made = api("POST", "/templates/geographic-explainer/projects", 201, json={"name": "Bab el-Mandeb"})
    studio = Studio.__new__(Studio)
    studio.client, studio.project_id, studio.base = client, made["project"]["id"], f"/api/v1/projects/{made['project']['id']}/production"
    job = studio.render(made["timeline_id"], kind="preview", start_ms=1500, end_ms=2500)
    assert job["status"] == "completed" and job["output"]["frames"] == 30


def test_a_template_can_be_added_to_an_existing_project(api, client):
    studio = Studio(client, topic="Rivers")
    timeline = studio.call("POST", "/timelines/from-template/news-analysis", 201)
    assert timeline["tracks"][0]["clips"] and len(studio.call("GET", "/sources")["geo_scenes"]) == 1
    studio.call("POST", "/timelines/from-template/nothing", 404)


def test_custom_templates_are_copied_edited_and_deleted(api):
    copied = api("POST", "/templates/border-changes/duplicate", 201)
    assert copied["name"] == "Border Changes (copy)" and not copied["built_in"]
    body = {key: copied[key] for key in ("name", "description", "category", "document")}
    body["name"], body["document"]["settings"]["export"]["fps"] = "Partitions", 25
    body["document"]["chapters"][0]["title"] = "Now"
    saved = api("PUT", f"/templates/{copied['id']}", json=body)
    assert (saved["name"], saved["fps"], saved["chapters"][0]) == ("Partitions", 25, "Now")
    assert api("GET", "/templates/border-changes")["fps"] == 30
    api("PUT", "/templates/border-changes", 409, json=body)
    api("DELETE", "/templates/border-changes", 409)
    api("DELETE", f"/templates/{copied['id']}", 204)
    api("GET", f"/templates/{copied['id']}", 404)
    assert len(api("GET", "/templates")) == 8


def test_a_timeline_becomes_a_template_without_its_media(api, client, media):
    studio = Studio(client, aspect_ratio="1:1", topic="x")
    photo, tone = studio.add(media["red.png"]), studio.add(media["tone.mp3"])
    scene = api("POST", f"/geo/projects/{studio.project_id}/scenes", 201, json={"name": "Delta", "center_lat": 30, "center_lon": 31, "zoom": 5, "camera": {"keyframes": [{"time_ms": 0, "lat": 30, "lon": 31, "zoom": 3}, {"time_ms": 2000, "lat": 30, "lon": 31, "zoom": 5}]}})
    timeline = studio.timeline()
    timeline["chapters"] = [{"uid": "chapter-01", "title": "Start", "start_ms": 0}]
    studio.save(timeline, visual=[
        clip("asset", 0, 1000, asset_id=photo["id"], label="Red"), clip("geo_scene", 1000, 2000, geo_scene_id=scene["id"], label="Delta", crossfade_ms=300), clip("text", 3000, 1000, text="{project} again", label="Title"),
    ], audio=[clip("asset", 0, 1000, asset_id=tone["id"], label="Tone")])
    template = api("POST", "/templates/from-timeline", 201, json={"name": "Mine", "project_id": studio.project_id, "timeline_id": timeline["id"]})
    clips = [item for track in template["document"]["tracks"] for item in track["clips"]]
    assert [item["kind"] for item in clips] == ["map", "text"] and clips[0]["crossfade_ms"] == 0
    assert "asset" not in json.dumps(template["document"]) and template["aspect_ratio"] == "1:1"
    made = api("POST", f"/templates/{template['id']}/projects", 201, json={"name": "Nile"})
    timeline = api("GET", f"/projects/{made['project']['id']}/production/timelines/{made['timeline_id']}")
    assert timeline["tracks"][0]["clips"][1]["text"] == "Nile again" and timeline["issues"] == []
    with db_session.SessionLocal() as db:
        copy_of_map = db.get(GeoScene, timeline["tracks"][0]["clips"][0]["geo_scene_id"])
        assert copy_of_map.id != scene["id"] and copy_of_map.camera["keyframes"][1]["zoom"] == 5


def test_template_files_survive_a_round_trip(api):
    file = api("GET", "/templates/conflict-history/file")
    assert (file["format"], file["version"]) == ("geochronicle-template", 1)
    imported = api("POST", "/templates/import", 201, json=json.loads(json.dumps(file)))
    assert not imported["built_in"]
    assert imported["document"] == api("GET", "/templates/conflict-history")["document"]


def test_bad_template_files_are_refused_and_nothing_is_created(api):
    good = api("GET", "/templates/country-profile/file")

    def broken(change):
        file = copy.deepcopy(good)
        change(file)
        return file

    def overlap(file):
        file["document"]["tracks"][3]["clips"][1]["start_ms"] = 600

    before = counts()
    for file, words in (
        (broken(lambda file: file.update(version=2)), "newer version"), (broken(lambda file: file.update(format="other")), "Format"), ({"tracks": []}, "required"),
        (broken(lambda file: file["document"]["tracks"][0]["clips"][0].update(map="missing")), "does not contain"), (broken(overlap), "overlap"),
        (broken(lambda file: file["document"]["tracks"][0]["clips"][0].update(asset_id=5)), "Extra inputs"), (broken(lambda file: file["document"]["tracks"][0]["clips"][0].update(crossfade_ms=500)), "crossfade"),
        (broken(lambda file: file["document"]["tracks"][4].update(clips=[{"kind": "text", "text": "x", "start_ms": 0, "duration_ms": 500}])), "Only picture tracks"),
        (broken(lambda file: file["document"].update(tracks=[{"kind": "audio", "name": "A"}])), "picture track"), (broken(lambda file: file["document"]["settings"]["export"].update(fps=77)), "Fps"),
        (broken(lambda file: file["document"]["tracks"][3]["clips"][0]["text_style"].update(font="x;}<script>")), "Font"),
    ):
        answer = api("POST", "/templates/import", 422, json=file)
        assert words in answer["detail"]["message"], (words, answer)
    assert counts() == before


def test_a_failure_while_creating_leaves_no_half_made_project(api, client, monkeypatch):
    before = counts()

    def fail(*_):
        raise RuntimeError("disk")

    monkeypatch.setattr(timelines, "save_timeline", fail)
    with pytest.raises(RuntimeError):
        api("POST", "/templates/news-analysis/projects", 201, json={"name": "Half"})
    assert counts() == before
