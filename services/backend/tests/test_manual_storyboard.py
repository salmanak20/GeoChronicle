"""Manual storyboard authoring and geographic-scene association, without any AI provider."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

AUTH = {"X-Geo-Token": "test-only-token"}


@pytest.fixture(autouse=True)
def forbid_ai_provider(monkeypatch):
    def fail():
        raise AssertionError("Manual storyboard workflows must not request an AI provider")
    monkeypatch.setattr("app.api.routes.content.configured_ai_provider", fail)


def make_project(client, name="Manual project"):
    response = client.post("/api/v1/projects", headers=AUTH, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_board(client, project_id, **fields):
    response = client.post(f"/api/v1/projects/{project_id}/storyboards", headers=AUTH, json={"title": "Danube corridor", **fields})
    assert response.status_code == 201, response.text
    return response.json()


def make_scene(client, project_id, board_id, **fields):
    response = client.post(f"/api/v1/storyboards/{board_id}/scenes", params={"project_id": project_id}, headers=AUTH, json={"title": "Vienna", **fields})
    assert response.status_code == 201, response.text
    return response.json()


def make_geo_scene(client, project_id, **fields):
    response = client.post(f"/api/v1/geo/projects/{project_id}/scenes", headers=AUTH, json={"name": "Map", "center_lat": 48, "center_lon": 16, "zoom": 4, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def link(client, project_id, geo_scene_id, storyboard_scene_id):
    return client.patch(f"/api/v1/geo/scenes/{geo_scene_id}", params={"project_id": project_id}, headers=AUTH, json={"storyboard_scene_id": storyboard_scene_id})


def boards_for(client, script_id):
    return client.get(f"/api/v1/scripts/{script_id}/storyboards", headers=AUTH).json()


def scene_edit(scene, **changes):
    return {**{key: value for key, value in scene.items() if key not in ("id", "scene_number")}, **changes}


def test_create_storyboard_without_a_script_adds_only_a_blank_one(client):
    pid = make_project(client)
    board = make_board(client, pid, title="  Danube corridor  ", description="  River history  ")
    assert (board["title"], board["description"], board["scenes"]) == ("Danube corridor", "River history", [])

    scripts = client.get(f"/api/v1/projects/{pid}/scripts", headers=AUTH).json()
    assert [script["id"] for script in scripts] == [board["script_id"]]
    assert len(scripts[0]["sections"]) == 7
    assert all(section["content"] == "" and not section["approved"] for section in scripts[0]["sections"])
    assert boards_for(client, board["script_id"]) == [board]


def test_storyboards_reuse_the_project_script(client):
    pid = make_project(client)
    first = make_board(client, pid)
    assert make_board(client, pid, title="Second")["script_id"] == first["script_id"]
    assert make_board(client, pid, title="Third", script_id=first["script_id"])["script_id"] == first["script_id"]
    assert len(client.get(f"/api/v1/projects/{pid}/scripts", headers=AUTH).json()) == 1
    assert [board["title"] for board in boards_for(client, first["script_id"])] == ["Third", "Second", "Danube corridor"]


def test_edit_storyboard_details(client):
    pid = make_project(client)
    board = make_board(client, pid, description="Draft")
    response = client.patch(f"/api/v1/storyboards/{board['id']}", params={"project_id": pid}, headers=AUTH, json={"title": "Rhine corridor", "description": " "})
    assert response.status_code == 200
    saved = boards_for(client, board["script_id"])[0]
    assert (saved["title"], saved["description"]) == ("Rhine corridor", None)


def test_create_and_edit_scenes(client):
    pid = make_project(client)
    board = make_board(client, pid)
    first = make_scene(client, pid, board["id"], narration_text="The river bends.", description="Aerial view")
    second = make_scene(client, pid, board["id"], title="Budapest")
    assert (first["scene_number"], second["scene_number"]) == (1, 2)
    assert (second["narration_text"], second["description"], second["duration_seconds"]) == ("", "", 20)

    edit = scene_edit(first, title="Vienna, 1815", narration_text="Delegates arrive.", script_section_key="hook")
    response = client.patch(f"/api/v1/storyboard-scenes/{first['id']}", params={"project_id": pid}, headers=AUTH, json=edit)
    assert response.status_code == 200, response.text
    scenes = boards_for(client, board["script_id"])[0]["scenes"]
    assert [scene["title"] for scene in scenes] == ["Vienna, 1815", "Budapest"]
    assert scenes[0]["narration_text"] == "Delegates arrive."


@pytest.mark.parametrize("payload", [{}, {"title": ""}, {"title": "   "}, {"title": "x" * 201}])
def test_blank_or_oversized_titles_are_rejected(client, payload):
    pid = make_project(client)
    assert client.post(f"/api/v1/projects/{pid}/storyboards", headers=AUTH, json=payload).status_code == 422
    assert client.get(f"/api/v1/projects/{pid}/scripts", headers=AUTH).json() == []
    board = make_board(client, pid)
    scene = make_scene(client, pid, board["id"])
    query = {"params": {"project_id": pid}, "headers": AUTH}
    assert client.patch(f"/api/v1/storyboards/{board['id']}", json=payload, **query).status_code == 422
    assert client.post(f"/api/v1/storyboards/{board['id']}/scenes", json=payload, **query).status_code == 422
    edit = scene_edit(scene)
    edit.pop("title")
    assert client.patch(f"/api/v1/storyboard-scenes/{scene['id']}", json={**edit, **payload}, **query).status_code == 422


def test_scene_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.content.MAX_SCENES_PER_STORYBOARD", 1)
    pid = make_project(client)
    board = make_board(client, pid)
    make_scene(client, pid, board["id"])
    response = client.post(f"/api/v1/storyboards/{board['id']}/scenes", params={"project_id": pid}, headers=AUTH, json={"title": "Extra"})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "scenes_limit"


def test_other_projects_cannot_read_or_change_storyboards(client):
    owner, other = make_project(client, "Owner"), make_project(client, "Other")
    board = make_board(client, owner)
    scene = make_scene(client, owner, board["id"])
    foreign = {"params": {"project_id": other}, "headers": AUTH}

    assert client.post(f"/api/v1/projects/{other}/storyboards", headers=AUTH, json={"title": "Steal", "script_id": board["script_id"]}).status_code == 404
    assert client.patch(f"/api/v1/storyboards/{board['id']}", json={"title": "Changed"}, **foreign).status_code == 404
    assert client.post(f"/api/v1/storyboards/{board['id']}/scenes", json={"title": "Injected"}, **foreign).status_code == 404
    assert client.patch(f"/api/v1/storyboard-scenes/{scene['id']}", json=scene_edit(scene, title="Changed"), **foreign).status_code == 404
    assert client.get(f"/api/v1/projects/{other}/scripts", headers=AUTH).json() == []
    assert client.get(f"/api/v1/geo/projects/{other}/context", headers=AUTH).json()["storyboard_scenes"] == []

    other_map = make_geo_scene(client, other)
    rejected = link(client, other, other_map["id"], scene["id"])
    assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "storyboard_scene_not_found"
    assert client.get(f"/api/v1/geo/scenes/{other_map['id']}", params={"project_id": other}, headers=AUTH).json()["storyboard_scene_id"] is None
    assert boards_for(client, board["script_id"]) == [{**board, "scenes": [scene]}]


def test_project_scope_is_required_and_missing_records_are_reported(client):
    pid = make_project(client)
    board = make_board(client, pid)
    assert client.post(f"/api/v1/storyboards/{board['id']}/scenes", headers=AUTH, json={"title": "No scope"}).status_code == 422
    assert client.post("/api/v1/projects/9999/storyboards", headers=AUTH, json={"title": "No project"}).status_code == 404
    assert client.patch("/api/v1/storyboards/9999", params={"project_id": pid}, headers=AUTH, json={"title": "No board"}).status_code == 404
    assert client.post(f"/api/v1/projects/{pid}/storyboards", json={"title": "No token"}).status_code == 401


def test_association_and_removal_persist_across_backend_restarts(client):
    pid = make_project(client)
    board = make_board(client, pid)
    scene = make_scene(client, pid, board["id"])
    geo = make_geo_scene(client, pid)
    context = client.get(f"/api/v1/geo/projects/{pid}/context", headers=AUTH).json()["storyboard_scenes"]
    assert [(row["id"], row["title"], row["storyboard_title"]) for row in context] == [(scene["id"], "Vienna", "Danube corridor")]

    linked = link(client, pid, geo["id"], scene["id"])
    assert linked.status_code == 200 and linked.json()["storyboard_scene_info"]["title"] == "Vienna"
    with TestClient(app) as restarted:
        saved = restarted.get(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH).json()[0]
        assert saved["storyboard_scene_id"] == scene["id"]
        assert boards_for(restarted, board["script_id"])[0]["scenes"][0]["title"] == "Vienna"
        removed = link(restarted, pid, geo["id"], None)
        assert removed.status_code == 200 and removed.json()["storyboard_scene_info"] is None
    with TestClient(app) as restarted:
        saved = restarted.get(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH).json()[0]
        assert saved["storyboard_scene_id"] is None
        assert boards_for(restarted, board["script_id"])[0]["scenes"][0]["id"] == scene["id"]


def test_linking_a_missing_scene_keeps_the_existing_association(client):
    pid = make_project(client)
    scene = make_scene(client, pid, make_board(client, pid)["id"])
    geo = make_geo_scene(client, pid, storyboard_scene_id=scene["id"])
    response = link(client, pid, geo["id"], 9999)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "storyboard_scene_not_found"
    saved = client.get(f"/api/v1/geo/scenes/{geo['id']}", params={"project_id": pid}, headers=AUTH).json()
    assert saved["storyboard_scene_id"] == scene["id"]


def test_deleting_the_project_removes_manual_storyboards(client):
    pid = make_project(client)
    board = make_board(client, pid)
    scene = make_scene(client, pid, board["id"])
    make_geo_scene(client, pid, storyboard_scene_id=scene["id"])
    assert client.delete(f"/api/v1/projects/{pid}", headers=AUTH).status_code == 204
    assert client.get(f"/api/v1/scripts/{board['script_id']}/storyboards", headers=AUTH).status_code == 404
    assert client.patch(f"/api/v1/storyboard-scenes/{scene['id']}", headers=AUTH, json=scene_edit(scene)).status_code == 404
