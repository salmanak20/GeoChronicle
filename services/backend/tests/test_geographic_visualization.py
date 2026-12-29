"""Phase 5 geographic visualization — backend tests."""
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.config import settings
from app.db.session import configure_database

AUTH = {"X-Geo-Token": "test-only-token"}

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [[[10.0, 40.0], [15.0, 40.0], [15.0, 45.0], [10.0, 45.0], [10.0, 40.0]]],
}


def create_project(client, name="Geo test"):
    response = client.post(
        "/api/v1/projects",
        headers=AUTH,
        json={"name": name, "topic": "History of borders", "target_duration_seconds": 300},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _make_scene(client, pid, name="Test scene"):
    r = client.post(
        f"/api/v1/geo/projects/{pid}/scenes",
        headers=AUTH,
        json={"name": name, "center_lat": 40.0, "center_lon": 20.0, "zoom": 4.0},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _seed_research_and_storyboard(client, pid):
    import app.api.routes.content as content_routes

    class FakeSearch:
        def search(self, topic, *, limit=8):
            return [
                {
                    "title": "Treaty archive",
                    "url": "https://archive.example/treaty",
                    "publisher": "State Archive",
                    "content": "Signed in Vienna in 1815.",
                    "provenance": {"provider": "mock"},
                }
            ]

    class FakeAI:
        def generate_json(self, *, system, prompt):
            if "Extract concise" in system:
                return {
                    "overview": "Treaty overview.",
                    "perspectives": ["diplomatic"],
                    "claims": [
                        {
                            "text": "The Congress of Vienna met in 1815.",
                            "category": "fact",
                            "source_urls": ["https://archive.example/treaty"],
                            "evidence": "Signed in Vienna in 1815.",
                        }
                    ],
                }
            if "Write a structured" in system:
                return {
                    "sections": {
                        "hook": "In 1815 borders shifted.",
                        "introduction": "Diplomats met in Vienna.",
                        "historical_background": "After years of war.",
                        "main_developments": "Negotiations redrew Europe.",
                        "turning_points": "Key treaties were signed.",
                        "geopolitical_implications": "A balance of power emerged.",
                        "conclusion": "Its legacy lasted decades.",
                    }
                }
            if "Convert the script" in system:
                return {
                    "scenes": [
                        {
                            "title": "Vienna Congress",
                            "script_section_key": "introduction",
                            "narration_text": "Diplomats met in Vienna.",
                            "description": "Map of Central Europe",
                            "duration_seconds": 15,
                            "visual_direction": "Zoom to Vienna",
                            "historical_events": ["Congress of Vienna"],
                            "geographic_references": ["Vienna", "Austria"],
                            "claim_ids": [],
                            "source_ids": [],
                            "transition_suggestion": "Crossfade",
                        }
                    ]
                }
            raise AssertionError(system)

    orig_search = content_routes.configured_search_provider
    orig_ai = content_routes.configured_ai_provider
    content_routes.configured_search_provider = FakeSearch
    content_routes.configured_ai_provider = FakeAI
    try:
        r = client.post(f"/api/v1/projects/{pid}/research-sessions", headers=AUTH, json={"source_limit": 2})
        assert r.status_code == 202
        sid = r.json()["id"]
        import time
        for _ in range(80):
            st = client.get(f"/api/v1/research-sessions/{sid}", headers=AUTH).json()
            if st["status"] == "completed":
                break
            time.sleep(0.02)
        assert st["status"] == "completed"
        sources = client.get(f"/api/v1/research-sessions/{sid}/sources", headers=AUTH).json()
        claims = client.get(f"/api/v1/research-sessions/{sid}/claims", headers=AUTH).json()
        script = client.post(
            f"/api/v1/projects/{pid}/scripts", headers=AUTH, json={"research_session_id": sid}
        ).json()
        board = client.post(f"/api/v1/scripts/{script['id']}/storyboards", headers=AUTH).json()
        return {"source": sources[0], "claim": claims[0], "storyboard_scene": board["scenes"][0]}
    finally:
        content_routes.configured_search_provider = orig_search
        content_routes.configured_ai_provider = orig_ai


# ── Migration ─────────────────────────────────────────────────────────────────

def test_phase5_migration_tables_exist(client):
    from app.db.session import get_session
    db = next(get_session())
    inspector = inspect(db.bind)
    tables = set(inspector.get_table_names())
    assert {"geo_scenes", "geo_places", "geo_markers", "geo_routes", "geo_regions", "geo_layers"}.issubset(tables)


def test_phase5_migration_preserves_phase1_to_4_data_on_upgrade_and_downgrade(client):
    project = create_project(client, "Preserved project")
    config = Config("alembic.ini")
    url = settings.resolved_database_url()
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

    command.downgrade(config, "0003_content_intelligence")
    tables_0003 = set(inspect(configure_database(url)).get_table_names())
    assert "geo_scenes" not in tables_0003
    assert "geo_regions" not in tables_0003
    assert "projects" in tables_0003

    command.upgrade(config, "head")
    tables_head = set(inspect(configure_database(url)).get_table_names())
    assert {"geo_scenes", "geo_places", "geo_markers", "geo_routes", "geo_regions", "geo_layers"}.issubset(tables_head)
    res = client.get(f"/api/v1/projects/{project['id']}", headers=AUTH)
    assert res.status_code == 200
    assert res.json()["name"] == "Preserved project"


# ── Places ────────────────────────────────────────────────────────────────────

def test_place_crud(client):
    project = create_project(client)
    pid = project["id"]

    r = client.post(
        f"/api/v1/geo/projects/{pid}/places",
        headers=AUTH,
        json={
            "name": "Constantinople",
            "latitude": 41.0082,
            "longitude": 28.9784,
            "country": "Turkey",
            "place_type": "city",
            "description": "Historic capital",
        },
    )
    assert r.status_code == 201, r.text
    place = r.json()
    assert place["name"] == "Constantinople"
    assert place["place_type"] == "city"
    assert abs(place["latitude"] - 41.0082) < 0.001

    r = client.get(f"/api/v1/geo/projects/{pid}/places", headers=AUTH)
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = client.get(f"/api/v1/geo/places/{place['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["name"] == "Constantinople"

    r = client.patch(
        f"/api/v1/geo/places/{place['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Istanbul", "country": None},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Istanbul"
    assert r.json()["country"] is None

    r = client.delete(f"/api/v1/geo/places/{place['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204
    r = client.get(f"/api/v1/geo/places/{place['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 404


def test_place_coordinate_validation(client):
    pid = create_project(client)["id"]
    r = client.post(
        f"/api/v1/geo/projects/{pid}/places",
        headers=AUTH,
        json={"name": "Bad lat", "latitude": 95.0, "longitude": 0.0},
    )
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/geo/projects/{pid}/places",
        headers=AUTH,
        json={"name": "Bad lon", "latitude": 0.0, "longitude": -185.0},
    )
    assert r.status_code == 422


# ── Scenes ────────────────────────────────────────────────────────────────────

def test_scene_crud_and_duplicate(client):
    pid = create_project(client)["id"]

    r = client.post(
        f"/api/v1/geo/projects/{pid}/scenes",
        headers=AUTH,
        json={
            "name": "Opening map",
            "center_lat": 48.8,
            "center_lon": 2.3,
            "zoom": 5.0,
            "bearing": 15.0,
            "pitch": 10.0,
            "aspect_ratio": "16:9",
        },
    )
    assert r.status_code == 201, r.text
    scene = r.json()
    assert scene["name"] == "Opening map"
    assert abs(scene["center_lat"] - 48.8) < 0.01
    assert [la["layer_type"] for la in scene["layers"]] == ["base", "regions", "routes", "markers"]

    # Add region, marker, route to scene before duplicating
    client.post(
        f"/api/v1/geo/scenes/{scene['id']}/regions",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Zone A", "region_type": "historical_territory", "boundary_status": "historical", "geojson": SAMPLE_POLYGON},
    )
    client.post(
        f"/api/v1/geo/scenes/{scene['id']}/markers",
        params={"project_id": pid},
        headers=AUTH,
        json={"label": "Paris", "latitude": 48.85, "longitude": 2.35, "category": "capital"},
    )
    client.post(
        f"/api/v1/geo/scenes/{scene['id']}/routes",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Corridor", "route_type": "trade", "points": [[2.35, 48.85], [16.37, 48.21]]},
    )

    r = client.get(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH)
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = client.get(f"/api/v1/geo/scenes/{scene['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 200

    r = client.patch(
        f"/api/v1/geo/scenes/{scene['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"zoom": 8.0, "name": "Updated map"},
    )
    assert r.status_code == 200
    assert r.json()["zoom"] == 8.0
    assert r.json()["name"] == "Updated map"

    r = client.post(f"/api/v1/geo/scenes/{scene['id']}/duplicate", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 201
    dup = r.json()
    assert "copy" in dup["name"]
    assert len(dup["markers"]) == 1
    assert len(dup["routes"]) == 1
    assert len(dup["regions"]) == 1
    assert len(dup["layers"]) == 4

    r = client.delete(f"/api/v1/geo/scenes/{scene['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204
    r = client.get(f"/api/v1/geo/scenes/{scene['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 404


def test_scene_camera_and_null_validation(client):
    pid = create_project(client)["id"]
    for bad in (
        {"name": "Bad lat", "center_lat": 95.0, "center_lon": 0.0, "zoom": 2.0},
        {"name": "Bad zoom", "center_lat": 0.0, "center_lon": 0.0, "zoom": 25.0},
        {"name": "Bad ratio", "center_lat": 0.0, "center_lon": 0.0, "zoom": 2.0, "aspect_ratio": "bad"},
    ):
        r = client.post(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH, json=bad)
        assert r.status_code == 422

    scene = _make_scene(client, pid)
    r = client.patch(
        f"/api/v1/geo/scenes/{scene['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": None},
    )
    assert r.status_code == 422


# ── Markers ───────────────────────────────────────────────────────────────────

def test_marker_crud_and_validation(client):
    pid = create_project(client)["id"]
    sid = _make_scene(client, pid)["id"]

    r = client.post(
        f"/api/v1/geo/scenes/{sid}/markers",
        params={"project_id": pid},
        headers=AUTH,
        json={
            "label": "Battle of Vienna",
            "latitude": 48.2,
            "longitude": 16.4,
            "category": "military",
            "color": "#c0392b",
            "size": 12,
        },
    )
    assert r.status_code == 201, r.text
    marker = r.json()
    assert marker["label"] == "Battle of Vienna"
    assert marker["category"] == "military"

    r = client.patch(
        f"/api/v1/geo/markers/{marker['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"label": "Siege of Vienna", "size": 16},
    )
    assert r.status_code == 200
    assert r.json()["label"] == "Siege of Vienna"
    assert r.json()["size"] == 16

    r = client.delete(f"/api/v1/geo/markers/{marker['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204

    for bad in (
        {"label": "Bad", "latitude": 100.0, "longitude": 0.0},
        {"label": "Bad", "latitude": 0.0, "longitude": 200.0},
        {"label": "Bad cat", "latitude": 0.0, "longitude": 0.0, "category": "not_a_category"},
        {"label": "Bad color", "latitude": 0.0, "longitude": 0.0, "color": "red"},
    ):
        assert client.post(
            f"/api/v1/geo/scenes/{sid}/markers", params={"project_id": pid}, headers=AUTH, json=bad
        ).status_code == 422


# ── Routes ────────────────────────────────────────────────────────────────────

def test_route_crud_and_validation(client):
    pid = create_project(client)["id"]
    sid = _make_scene(client, pid)["id"]

    r = client.post(
        f"/api/v1/geo/scenes/{sid}/routes",
        params={"project_id": pid},
        headers=AUTH,
        json={
            "name": "Silk Road segment",
            "route_type": "trade",
            "direction": "east",
            "color": "#f39c12",
            "width": 3,
            "line_style": "dashed",
            "points": [[39.9, 32.8], [45.0, 37.5], [51.4, 35.7]],
        },
    )
    assert r.status_code == 201, r.text
    route = r.json()
    assert route["name"] == "Silk Road segment"
    assert len(route["points"]) == 3

    r = client.patch(
        f"/api/v1/geo/routes/{route['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Silk Road", "width": 5},
    )
    assert r.status_code == 200
    assert r.json()["width"] == 5

    r = client.delete(f"/api/v1/geo/routes/{route['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204

    for bad_points in (
        [[200.0, 0.0], [10.0, 10.0]],
        [[10.0], [20.0, 20.0]],
        [[10.0, 10.0]],  # fewer than 2 points
    ):
        assert client.post(
            f"/api/v1/geo/scenes/{sid}/routes",
            params={"project_id": pid},
            headers=AUTH,
            json={"name": "Bad route", "points": bad_points},
        ).status_code == 422


# ── Regions & GeoJSON Validation ──────────────────────────────────────────────

def test_region_crud_and_geometry_validation(client):
    pid = create_project(client)["id"]
    sid = _make_scene(client, pid)["id"]

    r = client.post(
        f"/api/v1/geo/scenes/{sid}/regions",
        params={"project_id": pid},
        headers=AUTH,
        json={
            "name": "Disputed frontier",
            "region_type": "disputed_territory",
            "boundary_status": "disputed",
            "description": "Contested in 1920 treaties",
            "geojson": SAMPLE_POLYGON,
            "fill_color": "#bd765f",
            "fill_opacity": 0.35,
            "stroke_color": "#bd765f",
            "stroke_width": 2,
        },
    )
    assert r.status_code == 201, r.text
    reg = r.json()
    assert reg["boundary_status"] == "disputed"
    assert reg["geojson"]["type"] == "Polygon"

    r = client.patch(
        f"/api/v1/geo/regions/{reg['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Updated frontier", "fill_opacity": 0.5, "visible": False},
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Updated frontier"
    assert r.json()["visible"] is False

    r = client.delete(f"/api/v1/geo/regions/{reg['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204

    # Invalid GeoJSON geometries rejected
    invalid_geometries = [
        {"type": "Point", "coordinates": [10.0, 20.0]},  # not Polygon/MultiPolygon
        {"type": "Polygon", "coordinates": [[[10.0, 40.0], [15.0, 40.0], [15.0, 45.0], [11.0, 40.0]]]},  # unclosed ring
        {"type": "Polygon", "coordinates": [[[10.0, 40.0], [15.0, 40.0], [10.0, 40.0]]]},  # < 4 coords
        {"type": "Polygon", "coordinates": [[[190.0, 40.0], [15.0, 40.0], [15.0, 45.0], [190.0, 40.0]]]},  # lon out of range
    ]
    for geom in invalid_geometries:
        resp = client.post(
            f"/api/v1/geo/scenes/{sid}/regions",
            params={"project_id": pid},
            headers=AUTH,
            json={"name": "Bad region", "geojson": geom},
        )
        assert resp.status_code == 422, resp.text


# ── Layers & Reordering ───────────────────────────────────────────────────────

def test_layer_crud_and_reorder(client):
    pid = create_project(client)["id"]
    scene = _make_scene(client, pid)
    sid = scene["id"]

    r = client.post(
        f"/api/v1/geo/scenes/{sid}/layers",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Historical overlay", "layer_type": "custom", "visible": True, "ordering": 10, "opacity": 0.7},
    )
    assert r.status_code == 201, r.text
    layer = r.json()
    assert layer["name"] == "Historical overlay"
    assert layer["opacity"] == 0.7

    r = client.patch(
        f"/api/v1/geo/layers/{layer['id']}",
        params={"project_id": pid},
        headers=AUTH,
        json={"visible": False, "ordering": 5},
    )
    assert r.status_code == 200
    assert r.json()["visible"] is False

    # Reorder all 5 layers (4 default + 1 custom)
    all_ids = [la["id"] for la in scene["layers"]] + [layer["id"]]
    reversed_ids = list(reversed(all_ids))
    r = client.post(
        f"/api/v1/geo/scenes/{sid}/layers/reorder",
        params={"project_id": pid},
        headers=AUTH,
        json={"layer_ids": reversed_ids},
    )
    assert r.status_code == 200
    assert [la["id"] for la in r.json()] == reversed_ids
    persisted = client.get(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH).json()[0]
    assert [la["id"] for la in persisted["layers"]] == reversed_ids
    r = client.delete(f"/api/v1/geo/layers/{layer['id']}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 204

    assert client.post(
        f"/api/v1/geo/scenes/{sid}/layers",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Bad opacity", "layer_type": "custom", "opacity": 1.5},
    ).status_code == 422


def test_locked_marker_layer_rejects_content_edits_and_restores_after_read(client):
    pid = create_project(client)["id"]
    scene = _make_scene(client, pid)
    marker_layer = next(layer for layer in scene["layers"] if layer["layer_type"] == "markers")
    marker = client.post(
        f"/api/v1/geo/scenes/{scene['id']}/markers", params={"project_id": pid}, headers=AUTH,
        json={"label": "Protected", "latitude": 1, "longitude": 2, "layer_id": marker_layer["id"]},
    ).json()
    locked = client.patch(f"/api/v1/geo/layers/{marker_layer['id']}", params={"project_id": pid}, headers=AUTH, json={"locked": True})
    assert locked.status_code == 200 and locked.json()["locked"] is True
    restored = client.get(f"/api/v1/geo/projects/{pid}/scenes", headers=AUTH).json()[0]
    assert next(layer for layer in restored["layers"] if layer["id"] == marker_layer["id"])["locked"] is True
    denied_create = client.post(f"/api/v1/geo/scenes/{scene['id']}/markers", params={"project_id": pid}, headers=AUTH, json={"label": "Blocked", "latitude": 1, "longitude": 2, "layer_id": marker_layer["id"]})
    denied_update = client.patch(f"/api/v1/geo/markers/{marker['id']}", params={"project_id": pid}, headers=AUTH, json={"label": "Changed"})
    denied_delete = client.delete(f"/api/v1/geo/markers/{marker['id']}", params={"project_id": pid}, headers=AUTH)
    assert [denied_create.status_code, denied_update.status_code, denied_delete.status_code] == [409, 409, 409]
    denied_layer_change = client.patch(f"/api/v1/geo/layers/{marker_layer['id']}", params={"project_id": pid}, headers=AUTH, json={"name": "Changed"})
    assert denied_layer_change.status_code == 409
    unlocked = client.patch(f"/api/v1/geo/layers/{marker_layer['id']}", params={"project_id": pid}, headers=AUTH, json={"locked": False})
    assert unlocked.status_code == 200 and unlocked.json()["locked"] is False
    assert client.delete(f"/api/v1/geo/markers/{marker['id']}", params={"project_id": pid}, headers=AUTH).status_code == 204

# ── Cross-project isolation & Phase 4 relationships ───────────────────────────

def test_project_isolation_across_all_resources(client):
    p1 = create_project(client, "Project A")["id"]
    p2 = create_project(client, "Project B")["id"]

    place = client.post(
        f"/api/v1/geo/projects/{p1}/places",
        headers=AUTH,
        json={"name": "Place A", "latitude": 10.0, "longitude": 10.0},
    ).json()
    scene = _make_scene(client, p1, "Scene A")
    sid = scene["id"]
    marker = client.post(
        f"/api/v1/geo/scenes/{sid}/markers",
        params={"project_id": p1},
        headers=AUTH,
        json={"label": "M1", "latitude": 10.0, "longitude": 10.0},
    ).json()
    route = client.post(
        f"/api/v1/geo/scenes/{sid}/routes",
        params={"project_id": p1},
        headers=AUTH,
        json={"name": "R1", "points": [[10.0, 10.0], [12.0, 12.0]]},
    ).json()
    region = client.post(
        f"/api/v1/geo/scenes/{sid}/regions",
        params={"project_id": p1},
        headers=AUTH,
        json={"name": "Reg1", "geojson": SAMPLE_POLYGON},
    ).json()
    layer = scene["layers"][0]

    # Project B cannot list, get, patch, duplicate, or delete Project A resources
    assert client.get(f"/api/v1/geo/projects/{p2}/places", headers=AUTH).json() == []
    assert client.get(f"/api/v1/geo/projects/{p2}/scenes", headers=AUTH).json() == []

    for method, url in (
        ("get", f"/api/v1/geo/places/{place['id']}"),
        ("patch", f"/api/v1/geo/places/{place['id']}"),
        ("delete", f"/api/v1/geo/places/{place['id']}"),
        ("get", f"/api/v1/geo/scenes/{sid}"),
        ("patch", f"/api/v1/geo/scenes/{sid}"),
        ("post", f"/api/v1/geo/scenes/{sid}/duplicate"),
        ("delete", f"/api/v1/geo/scenes/{sid}"),
        ("patch", f"/api/v1/geo/markers/{marker['id']}"),
        ("delete", f"/api/v1/geo/markers/{marker['id']}"),
        ("patch", f"/api/v1/geo/routes/{route['id']}"),
        ("delete", f"/api/v1/geo/routes/{route['id']}"),
        ("patch", f"/api/v1/geo/regions/{region['id']}"),
        ("delete", f"/api/v1/geo/regions/{region['id']}"),
        ("patch", f"/api/v1/geo/layers/{layer['id']}"),
        ("delete", f"/api/v1/geo/layers/{layer['id']}"),
    ):
        body = {} if method == "patch" else None
        resp = client.request(method.upper(), url, params={"project_id": p2}, headers=AUTH, json=body)
        assert resp.status_code == 404, f"{method} {url} leaked across projects: {resp.status_code}"


def test_phase4_relationships_and_cross_project_link_rejection(client):
    p1 = create_project(client, "Project A")["id"]
    p2 = create_project(client, "Project B")["id"]
    p1_data = _seed_research_and_storyboard(client, p1)
    p2_scene = _make_scene(client, p2, "B Scene")

    # Project geo context returns P1's storyboard scene, claim, and source
    ctx = client.get(f"/api/v1/geo/projects/{p1}/context", headers=AUTH)
    assert ctx.status_code == 200
    body = ctx.json()
    assert len(body["storyboard_scenes"]) == 1
    assert len(body["claims"]) == 1
    assert len(body["sources"]) == 1

    # Link P1 geo scene to P1 storyboard scene
    scene = client.post(
        f"/api/v1/geo/projects/{p1}/scenes",
        headers=AUTH,
        json={
            "name": "Vienna 1815",
            "center_lat": 48.2,
            "center_lon": 16.37,
            "zoom": 5.0,
            "storyboard_scene_id": p1_data["storyboard_scene"]["id"],
        },
    )
    assert scene.status_code == 201
    scene_json = scene.json()
    assert scene_json["storyboard_scene_info"]["title"] == "Vienna Congress"

    # Link marker to claim & source — does NOT auto-verify claim!
    marker = client.post(
        f"/api/v1/geo/scenes/{scene_json['id']}/markers",
        params={"project_id": p1},
        headers=AUTH,
        json={
            "label": "Hofburg Palace",
            "latitude": 48.2065,
            "longitude": 16.3653,
            "category": "event",
            "claim_id": p1_data["claim"]["id"],
            "source_id": p1_data["source"]["id"],
        },
    )
    assert marker.status_code == 201
    m_json = marker.json()
    assert m_json["claim_info"]["verification_status"] == "unverified"
    assert m_json["source_info"]["title"] == "Treaty archive"

    # Reject cross-project storyboard_scene_id, claim_id, and source_id
    assert client.post(
        f"/api/v1/geo/projects/{p2}/scenes",
        headers=AUTH,
        json={"name": "Cross", "storyboard_scene_id": p1_data["storyboard_scene"]["id"]},
    ).status_code == 422

    assert client.post(
        f"/api/v1/geo/scenes/{p2_scene['id']}/markers",
        params={"project_id": p2},
        headers=AUTH,
        json={
            "label": "Cross claim",
            "latitude": 0.0,
            "longitude": 0.0,
            "claim_id": p1_data["claim"]["id"],
        },
    ).status_code == 422

    # Also reject cross-project update on marker
    m2 = client.post(
        f"/api/v1/geo/scenes/{p2_scene['id']}/markers",
        params={"project_id": p2},
        headers=AUTH,
        json={"label": "Own marker", "latitude": 0.0, "longitude": 0.0},
    ).json()
    assert client.patch(
        f"/api/v1/geo/markers/{m2['id']}",
        params={"project_id": p2},
        headers=AUTH,
        json={"source_id": p1_data["source"]["id"]},
    ).status_code == 422


# ── Authentication ────────────────────────────────────────────────────────────

def test_geo_endpoints_require_auth(client):
    assert client.get("/api/v1/geo/projects/1/scenes").status_code == 401
    assert client.post("/api/v1/geo/projects/1/scenes", json={"name": "x"}).status_code == 401
    assert client.get("/api/v1/geo/projects/1/context").status_code == 401


# ── Persistence ───────────────────────────────────────────────────────────────

def test_scene_persists_across_queries(client):
    pid = create_project(client)["id"]
    sid = _make_scene(client, pid)["id"]

    client.post(
        f"/api/v1/geo/scenes/{sid}/markers",
        params={"project_id": pid},
        headers=AUTH,
        json={"label": "Rome", "latitude": 41.9, "longitude": 12.5, "category": "city"},
    )
    client.post(
        f"/api/v1/geo/scenes/{sid}/routes",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Via Appia", "route_type": "historical", "points": [[12.5, 41.9], [13.0, 42.0]]},
    )
    client.post(
        f"/api/v1/geo/scenes/{sid}/regions",
        params={"project_id": pid},
        headers=AUTH,
        json={"name": "Latium", "region_type": "historical_territory", "boundary_status": "historical", "geojson": SAMPLE_POLYGON},
    )

    r = client.get(f"/api/v1/geo/scenes/{sid}", params={"project_id": pid}, headers=AUTH)
    assert r.status_code == 200
    data = r.json()
    assert len(data["markers"]) == 1
    assert data["markers"][0]["label"] == "Rome"
    assert len(data["routes"]) == 1
    assert data["routes"][0]["name"] == "Via Appia"
    assert len(data["regions"]) == 1
    assert data["regions"][0]["name"] == "Latium"
    assert any(la["layer_type"] == "base" for la in data["layers"])
