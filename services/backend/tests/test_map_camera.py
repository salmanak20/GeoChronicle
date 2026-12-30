"""Animated map cameras: the maths, the presets, and what the exported video shows in every frame."""
import json
import math
import subprocess
from pathlib import Path

import pytest

from app.services import camera, graphics, map_render, render
from app.services.media import MediaError
from production_helpers import HEADERS, Studio, ffmpeg, is_colour, make_media, pixel

CONTRACT = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "map-camera.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    return make_media(tmp_path_factory.mktemp("media"))


@pytest.fixture
def studio(client):
    return Studio(client, aspect_ratio="16:9")


def key(time_ms, lat=0.0, lon=0.0, zoom=3.0, bearing=0.0, easing="linear", path="direct"):
    return {"time_ms": time_ms, "lat": lat, "lon": lon, "zoom": zoom, "bearing": bearing, "easing": easing, "path": path}


def geo(studio, method, path, status=200, **kwargs):
    response = studio.client.request(method, f"/api/v1/geo{path}", headers=HEADERS, params={"project_id": studio.project_id}, **kwargs)
    assert response.status_code == status, response.text
    return response.json() if response.content else None


def scene(studio, *, base=True, markers=(), **values):
    row = geo(studio, "POST", f"/projects/{studio.project_id}/scenes", 201, json={"name": "Map", "center_lat": 0, "center_lon": 0, "zoom": 3, **values})
    if not base:
        layer = next(layer for layer in row["layers"] if layer["layer_type"] == "base")
        geo(studio, "PATCH", f"/layers/{layer['id']}", json={"visible": False})
    for index, (lat, lon, colour) in enumerate(markers):
        geo(studio, "POST", f"/scenes/{row['id']}/markers", 201, json={"label": f"M{index}", "latitude": lat, "longitude": lon, "color": colour, "size": 24})
    labels = geo(studio, "POST", f"/scenes/{row['id']}/layers", 201, json={"name": "Labels", "layer_type": "labels", "visible": False})
    assert labels["visible"] is False
    return geo(studio, "GET", f"/scenes/{row['id']}")


def map_clip(row, uid="mapclip01", start=0, duration=2000, **values):
    return {"uid": uid, "kind": "geo_scene", "geo_scene_id": row["id"], "label": row["name"], "start_ms": start, "duration_ms": duration, **values}


def frames(path, width, height):
    raw = ffmpeg("-i", str(path), "-vf", "scale=in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")
    size = width * height * 3
    assert len(raw) % size == 0
    return [raw[index:index + size] for index in range(0, len(raw), size)]


def centre_of(frame, width, height, channel=0):
    """The middle of the pixels where one colour channel dominates."""
    total = x_sum = y_sum = 0
    for y in range(0, height, 2):
        row = frame[y * width * 3:(y + 1) * width * 3]
        colour, others = row[channel::3], [row[other::3] for other in range(3) if other != channel]
        for x in range(0, width, 2):
            if colour[x] > 150 and others[0][x] < 90 and others[1][x] < 90:
                total, x_sum, y_sum = total + 1, x_sum + x, y_sum + y
    return (x_sum / total + 0.5, y_sum / total + 0.5) if total > 20 else None


# ── Maths ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("case", CONTRACT["moves"], ids=lambda case: case["name"])
def test_camera_positions_follow_the_shared_contract(case):
    for row in case["views"]:
        view = camera.view_at(case["keyframes"], row["ms"])
        assert (view.x, view.y, view.zoom, view.bearing) == pytest.approx(row["view"], abs=1e-8)


@pytest.mark.parametrize("case", CONTRACT["projection"])
def test_screen_positions_follow_the_shared_contract(case):
    project = graphics._Projection(camera.View(*case["view"]), *case["size"])
    assert project.turned(*project.flat(case["point"])) == pytest.approx(case["screen"], abs=1e-5)


@pytest.mark.parametrize("path", ["direct", "fly"])
@pytest.mark.parametrize("easing", ["linear", "smooth", "ease_in", "ease_out"])
def test_moves_are_continuous_and_hit_every_keyframe(path, easing):
    keyframes = [key(0, 41.9, 12.5, 6), key(1500, 34.3, 108.9, 5.5, 40, easing, path), key(3000, -33.9, 18.4, 3, -170, easing, path)]
    for frame in keyframes:
        for ms in (frame["time_ms"] - 0.01, frame["time_ms"], frame["time_ms"] + 0.01):
            view, exact = camera.view_at(keyframes, max(0, ms)), camera.view_of(frame)
            assert ((view.x - exact.x + 0.5) % 1 - 0.5, view.y - exact.y, view.zoom - exact.zoom) == pytest.approx((0, 0, 0), abs=1e-3)
    views = [camera.view_at(keyframes, ms) for ms in range(0, 3001, 10)]
    for before, after in zip(views, views[1:]):
        # Never a jump: in one hundredth of a second the picture shifts by a fraction of its width.
        shift = abs((after.x - before.x + 0.5) % 1 - 0.5) * camera.TILE * 2 ** before.zoom / camera.REFERENCE
        assert shift < 0.25 and abs(after.zoom - before.zoom) < 0.2


def test_a_direct_zoom_keeps_its_target_still_on_screen():
    # Two views share exactly one fixed point. Zooming between them must not let it drift.
    start, end = camera.View(0.5, 0.5, 2), camera.View(0.6, 0.45, 6)
    ratio = 2 ** -start.zoom / (2 ** -start.zoom - 2 ** -end.zoom)
    fixed = (start.x + (end.x - start.x) * ratio, start.y + (end.y - start.y) * ratio)
    spots = []
    for step in range(11):
        project = graphics._Projection(camera.between(start, end, "direct", step / 10), 1920, 1080)
        spots.append(project.flat(fixed))
    assert all(spot == pytest.approx(spots[0], abs=1e-6) for spot in spots)


def test_a_flight_pulls_back_over_long_distances_but_not_short_ones():
    far = [camera.between(camera.View(0.2, 0.4, 6), camera.View(0.8, 0.4, 6), "fly", step / 20).zoom for step in range(21)]
    near = [camera.between(camera.View(0.5, 0.4, 6), camera.View(0.5005, 0.4, 6), "fly", step / 20).zoom for step in range(21)]
    # The peak follows from the published formula: the view is about CURVE² / 2 times as wide as the distance.
    peak = math.log2(camera.REFERENCE / (camera.CURVE ** 2 / 2 * 0.4 * camera.TILE))
    assert min(far) == pytest.approx(peak, abs=0.05) and min(near) > 5.9 and far[0] == far[-1] == 6


def test_easing_starts_and_stops_as_named():
    assert [camera.ease(kind, 0.25) for kind in ("linear", "smooth", "ease_in", "ease_out")] == [0.25, 0.15625, 0.0625, 0.4375]
    assert all(camera.ease(kind, 0) == 0 and camera.ease(kind, 1) == 1 for kind in ("linear", "smooth", "ease_in", "ease_out"))


# ── Saving and presets ────────────────────────────────────────────────────────

def test_cameras_are_saved_restored_copied_and_checked(studio):
    row = scene(studio)
    assert row["camera"] is None and row["overlays"] == []
    move = {"keyframes": [key(0, 41, 29, 3), key(4000, 48, 2, 6, 15, "smooth", "fly")]}
    geo(studio, "PATCH", f"/scenes/{row['id']}", json={"camera": move})
    assert geo(studio, "GET", f"/scenes/{row['id']}")["camera"] == move
    assert geo(studio, "POST", f"/scenes/{row['id']}/duplicate", 201)["camera"] == move
    assert studio.call("GET", "/sources")["geo_scenes"][0]["camera_ms"] == 4000
    for bad in (
        [], [key(500)], [key(0), key(50)], [key(0), key(2000), key(1000)], [key(0, 95)], [key(0, zoom=40)], [{**key(0), "easing": "bounce"}], [{**key(0), "extra": 1}], [key(index * 200) for index in range(51)],
    ):
        geo(studio, "PATCH", f"/scenes/{row['id']}", 422, json={"camera": {"keyframes": bad}})
    geo(studio, "PATCH", f"/scenes/{row['id']}", json={"camera": None})
    assert geo(studio, "GET", f"/scenes/{row['id']}")["camera"] is None


def box(left, bottom, right, top):
    return {"type": "Polygon", "coordinates": [[[left, bottom], [right, bottom], [right, top], [left, top], [left, bottom]]]}


def test_every_built_in_preset_frames_its_subject(studio):
    row = scene(studio, markers=[(41, 29, "#ff0000"), (30, 31, "#ff0000"), (48, 2, "#ff0000")])
    options = geo(studio, "GET", "/camera/presets")
    assert [preset["id"] for preset in options["built_in"]] == [
        "global_overview", "country_focus", "regional_focus", "city_focus", "border_transition", "territory_expansion", "migration_route", "trade_route", "movement_overview",
    ]
    assert "Egypt" in options["countries"] and len(options["countries"]) == 177
    base = f"/scenes/{row['id']}"
    missing = geo(studio, "POST", f"{base}/camera/preset", 422, json={"preset": "migration_route", "duration_ms": 8000})
    assert missing["detail"]["message"] == "Add a route to this map first."
    geo(studio, "POST", f"{base}/camera/preset", 422, json={"preset": "border_transition", "duration_ms": 8000})
    route = geo(studio, "POST", f"{base}/routes", 201, json={"name": "Silk Road", "points": [[29, 41], [51, 35], [77, 39], [109, 34]]})
    for name, shape in (("West", box(20, 35, 30, 45)), ("East", box(30, 35, 45, 45)), ("South", box(20, 20, 45, 35))):
        geo(studio, "POST", f"{base}/regions", 201, json={"name": name, "geojson": shape})

    subjects = {"country_focus": {"country": "Egypt"}, "city_focus": {"marker_id": geo(studio, "GET", base)["markers"][1]["id"]}, "migration_route": {"route_id": route["id"]}}
    final = {}
    for preset in options["built_in"]:
        made = geo(studio, "POST", f"{base}/camera/preset", json={"preset": preset["id"], "duration_ms": preset["duration_ms"], **subjects.get(preset["id"], {})})
        assert made["keyframes"][-1]["time_ms"] == preset["duration_ms"] and camera.moves(made), preset["id"]
        geo(studio, "PATCH", base, json={"camera": made})  # Every preset is a camera the scene accepts.
        final[preset["id"]] = made["keyframes"]

    def shows(frame, lat, lon):
        x, y = graphics._Projection(camera.view_of(frame), 1920, 1080).flat(camera.unit(lon, lat))
        return 0 <= x <= 1920 and 0 <= y <= 1080

    assert shows(final["country_focus"][-1], 30, 31) and not shows(final["country_focus"][-1], 48, 2) and shows(final["country_focus"][0], 48, 2)
    assert (final["city_focus"][-1]["lat"], final["city_focus"][-1]["lon"]) == pytest.approx((30, 31), abs=1e-3)
    assert shows(final["territory_expansion"][-1], 20.5, 44) and not shows(final["territory_expansion"][0], 20.5, 44)
    assert (final["migration_route"][0]["lat"], final["migration_route"][0]["lon"]) == pytest.approx((41, 29), abs=1e-3)
    assert all(shows(final[name][-1], lat, lon) for name in ("migration_route", "trade_route") for lat, lon in ((41, 29), (34, 109)))
    assert all(shows(final["movement_overview"][-1], lat, lon) for lat, lon in ((41, 29), (30, 31), (48, 2)))
    assert geo(studio, "POST", f"{base}/camera/preset", 404, json={"preset": "country_focus", "duration_ms": 5000, "country": "Atlantis"})["detail"]["code"] == "country_not_found"


def test_saved_presets_are_reused_replaced_and_moved_to_another_map(studio):
    row = scene(studio, center_lat=10, center_lon=20)
    move = {"keyframes": [key(0, 40, -10, 3), key(3000, 50, 0, 6)]}
    saved = geo(studio, "POST", "/camera/presets", 201, json={"name": " Slow push ", "camera": move})
    assert saved["name"] == "Slow push" and saved["duration_ms"] == 3000
    assert geo(studio, "POST", f"/scenes/{row['id']}/camera/saved/{saved['id']}", json={}) == move
    moved = geo(studio, "POST", f"/scenes/{row['id']}/camera/saved/{saved['id']}", json={"recentre": True})["keyframes"]
    assert (moved[-1]["lat"], moved[-1]["lon"]) == pytest.approx((10, 20), abs=1e-3) and moved[0]["lon"] == pytest.approx(10, abs=1e-3)
    again = geo(studio, "POST", "/camera/presets", 201, json={"name": "Slow push", "camera": {"keyframes": [key(0), key(1000, 5)]}})
    assert again["id"] == saved["id"] and len(geo(studio, "GET", "/camera/presets")["saved"]) == 1
    geo(studio, "DELETE", f"/camera/presets/{saved['id']}", 204)
    geo(studio, "DELETE", f"/camera/presets/{saved['id']}", 404)


# ── The exported video ────────────────────────────────────────────────────────

def expected_spot(keyframes, ms, lat, lon, width, height):
    project = graphics._Projection(camera.view_at(keyframes, ms), width, height)
    return project.turned(*project.flat(camera.unit(lon, lat)))


@pytest.mark.parametrize("fps", [24, 25, 30])
def test_every_exported_frame_shows_the_camera_position_of_its_time(studio, fps):
    move = [key(0, 0, -12, 3), key(1200, 8, 10, 4.2, 50, "smooth", "fly"), key(2000, 0, 0, 3.4, 0, "ease_out")]
    row = scene(studio, base=False, markers=[(3, 2, "#ff0000")], camera={"keyframes": move})
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": fps, "quality": "draft"}
    saved = studio.save(timeline, visual=[map_clip(row, duration=2400)])
    assert not [issue for issue in saved["issues"] if issue["severity"] == "error"]
    job = studio.render(timeline["id"])
    assert job["status"] == "completed", job
    pictures = frames(studio.output(job), 1280, 720)
    assert len(pictures) == round(2.4 * fps)
    for index, picture in enumerate(pictures):
        spot = centre_of(picture, 1280, 720)
        expected = expected_spot(move, index * 1000 / fps, 3, 2, 1280, 720)
        assert spot is not None and math.dist(spot, expected) < 1.6, (index, spot, expected)


def test_a_later_part_of_a_split_map_continues_the_move_and_the_still_matches(studio, tmp_path):
    move = [key(0, 0, -15, 3), key(3000, 0, 15, 3)]
    row = scene(studio, base=False, markers=[(0, 0, "#ff0000")], camera={"keyframes": move})
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": 25, "quality": "draft"}
    studio.save(timeline, visual=[map_clip(row, "mapfirst1", 0, 1000), map_clip(row, "mapsecond", 1000, 1000, source_in_ms=2000)])
    job = studio.render(timeline["id"])
    pictures = frames(studio.output(job), 1280, 720)
    for index in (0, 24, 25, 49):
        ms = index * 40 if index < 25 else 2000 + (index - 25) * 40
        assert math.dist(centre_of(pictures[index], 1280, 720), expected_spot(move, ms, 0, 0, 1280, 720)) < 1.6, index
    still = tmp_path / "still.png"
    still.write_bytes(studio.call("GET", f"/stills/geo/{row['id']}?time_ms=2400").content)
    still_frame = frames(still, 960, 540)[0]
    assert math.dist(centre_of(still_frame, 960, 540), expected_spot(move, 2400, 0, 0, 960, 540)) < 1.6
    # A preview of the middle shows the same moment as the final video.
    preview = studio.render(timeline["id"], kind="preview", start_ms=1200, end_ms=1800)
    width, height = preview["output"]["width"], preview["output"]["height"]
    assert math.dist(centre_of(frames(studio.output(preview), width, height)[0], width, height), expected_spot(move, 2200, 0, 0, width, height)) < 1.6


def test_the_same_map_always_gives_the_same_frames(studio, tmp_path):
    row = scene(studio, markers=[(10, 10, "#ff0000")], camera={"keyframes": [key(0, 20, 0, 2.5), key(600, 30, 30, 4, 20, "smooth", "fly")]})
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": 24, "quality": "draft"}
    studio.save(timeline, visual=[map_clip(row, duration=600)])
    first, second = (studio.output(studio.render(timeline["id"])).read_bytes() for _ in range(2))
    assert first == second


def test_long_moves_are_drawn_in_parts_without_a_seam(studio, monkeypatch):
    monkeypatch.setattr(map_render, "FRAMES_PER_PART", 7)
    move = [key(0, 0, -15, 3), key(1000, 0, 15, 3)]
    row = scene(studio, base=False, markers=[(0, 0, "#ff0000")], camera={"keyframes": move})
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": 24, "quality": "draft"}
    studio.save(timeline, visual=[map_clip(row, duration=1000, effects={"opacity": 0.999, "placement": {"scale": 1, "x": 0, "y": 0}})])
    pictures = frames(studio.output(studio.render(timeline["id"])), 1280, 720)
    for index in range(24):
        assert math.dist(centre_of(pictures[index], 1280, 720), expected_spot(move, index * 1000 / 24, 0, 0, 1280, 720)) < 1.6, index


def test_pictures_stand_on_their_place_while_the_camera_moves(studio, media, tmp_path):
    photo = studio.add(media["yellow.webp"])  # 640 by 360.
    move = [key(0, 0, -10, 3), key(1000, 0, 10, 3)]
    pinned = {"uid": "picture-01", "asset_id": photo["id"], "lat": -5, "lon": 0, "width": 20}
    row = scene(studio, camera={"keyframes": move}, overlays=[pinned])
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": 25, "quality": "draft"}
    studio.save(timeline, visual=[map_clip(row, duration=1000)])
    output = studio.output(studio.render(timeline["id"]))
    for index in (1, 12, 23):
        x, y = expected_spot(move, index * 40, -5, 0, 1280, 720)
        middle = (x / 1280, (y - 14 * 1.6 - 72) / 720)  # 256 by 144 pixels, above its place.
        assert is_colour(pixel(output, index * 0.04 + 0.01, *middle), (255, 255, 0), 24), index
        assert not is_colour(pixel(output, index * 0.04 + 0.01, x / 1280, (y + 10) / 720), (255, 255, 0), 60)

    # The picture is protected while it is used, and the map survives without it.
    refused = studio.call("DELETE", f"/assets/{photo['id']}", 409)
    assert "map “Map”" in refused["detail"]["message"]
    studio.call("DELETE", f"/assets/{photo['id']}?force=true", 204)
    assert geo(studio, "GET", f"/scenes/{row['id']}")["overlays"] == []
    sound = studio.add(media["tone.mp3"])
    geo(studio, "PATCH", f"/scenes/{row['id']}", 404, json={"overlays": [{**pinned, "asset_id": sound["id"]}]})
    geo(studio, "PATCH", f"/scenes/{row['id']}", 422, json={"overlays": [{**pinned, "width": 200}]})


def test_a_map_crossfades_and_moves_with_clip_effects(studio, media):
    row = scene(studio, base=False, markers=[(0, 0, "#ff0000")], camera={"keyframes": [key(0, 0, -10, 3), key(2000, 0, 10, 3)]})
    red = studio.add(media["red.png"])
    timeline = studio.timeline()
    timeline["export_settings"] = {"resolution": "720p", "fps": 30, "quality": "draft"}
    studio.save(timeline, visual=[
        map_clip(row, duration=1000, effects={"placement": {"scale": 1, "x": 0, "y": 0}, "move_to": {"scale": 1.5, "x": 0, "y": 0}}),
        {"uid": "redclip01", "kind": "asset", "asset_id": red["id"], "label": "Red", "start_ms": 1000, "duration_ms": 1000, "crossfade_ms": 400},
    ])
    job = studio.render(timeline["id"])
    assert job["status"] == "completed" and job["output"]["frames"] == 60
    assert is_colour(pixel(studio.output(job), 1.9), (255, 0, 0), 24) and is_colour(pixel(studio.output(job), 0.1, 0.02, 0.02), (21, 32, 31), 12)


def test_cancelling_while_a_map_is_drawn_leaves_nothing(studio, monkeypatch):
    monkeypatch.setattr(map_render, "FRAMES_PER_PART", 20)
    row = scene(studio, camera={"keyframes": [key(0, 0, 0, 2), key(60_000, 40, 90, 6, 90, "linear", "fly")]})
    timeline = studio.timeline()
    studio.save(timeline, visual=[map_clip(row, duration=60_000)])
    job = studio.call("POST", f"/timelines/{timeline['id']}/renders", 202, json={})
    import time
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        now = studio.call("GET", f"/renders/{job['id']}")
        if now["stage"].startswith("Drawing map movement") and now["progress"] > 5:
            break
        time.sleep(0.05)
    assert 5 < now["progress"] < 85
    cancelled = studio.call("POST", f"/renders/{job['id']}/cancel")
    assert cancelled["status"] == "cancelled" and not render._work_dir(job["id"]).exists()
    names = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name='ffmpeg.exe'\" | ForEach-Object CommandLine"], capture_output=True, text=True, timeout=60).stdout
    assert "map0" not in names
    assert studio.call("GET", f"/timelines/{timeline['id']}")["tracks"][0]["clips"]
