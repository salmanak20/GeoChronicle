"""Phase 7: effects, titles, mixing, and chapters, checked in the files FFmpeg produces."""
import json
import subprocess
from pathlib import Path

import pytest

from app.db import session
from app.models import ProductionTimeline
from app.schemas.production import Effects, HistoryRange, RenderRequest, TextStyle
from app.services import effects as fx, render, titles
from tests.production_helpers import HEADERS, Studio, clip, ffmpeg, is_colour, loudness, make_media, pixel

RED, GREEN, BLUE, YELLOW, BLACK, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 0, 0), (255, 255, 255)
FAST = {"resolution": "720p", "fps": 30, "quality": "draft"}
CONTRACT = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "clip-effects.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    files = make_media(tmp_path_factory.mktemp("media"))
    folder = files["red.png"].parent
    # Left half red, right half blue, with a green band along the top: shows position, size, and direction.
    files["halves.png"], files["grey.png"] = folder / "halves.png", folder / "grey.png"
    ffmpeg("-f", "lavfi", "-i", "color=0xff0000:s=1280x720,format=rgb24,drawbox=x=640:w=640:h=720:c=0x0000ff:t=fill,drawbox=h=72:c=0x00ff00:t=fill", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", str(files["halves.png"]))
    ffmpeg("-f", "lavfi", "-i", "color=0x969696:s=640x360,format=rgb24,drawbox=x=320:w=320:c=0xc83c3c:t=fill", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", str(files["grey.png"]))
    return files


@pytest.fixture
def studio(client):
    return Studio(client)


def _timeline(studio, **settings_):
    timeline = studio.timeline()
    timeline["export_settings"] = {**FAST, **settings_}
    return timeline


def _overlay(clips, **more):
    return {"uid": "visual-over", "kind": "visual", "name": "Titles", "clips": clips, **more}


def _frame(path, seconds: float, size: tuple[int, int]) -> bytes:
    return ffmpeg("-ss", f"{seconds:.3f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={size[0]}:{size[1]}:flags=area:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")


def _ink(path, seconds: float, threshold: int = 150) -> tuple[float, float, float, float] | None:
    """The box around bright pixels, in percent of the frame."""
    width, height = 320, 180
    raw = _frame(path, seconds, (width, height))
    points = [(i % width, i // width) for i in range(width * height) if min(raw[i * 3:i * 3 + 3]) > threshold]
    if not points:
        return None
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs) / width * 100, max(xs) / width * 100, min(ys) / height * 100, max(ys) / height * 100


# ── Shared formulas ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("case", CONTRACT["colour"], ids=lambda case: case["name"])
def test_colour_matrices_match_the_contract(case):
    matrix = fx.colour_matrix(Effects(**case["effects"]))
    if case["matrix"] is None:
        assert matrix is None
    else:
        assert [value for row in matrix for value in row] == pytest.approx([value for row in case["matrix"] for value in row], abs=1e-4)


def test_ducking_matches_the_contract():
    spans = fx.merge_spans([tuple(span) for span in CONTRACT["ducking"]["speech"]])
    assert spans == [tuple(span) for span in CONTRACT["ducking"]["merged"]]
    for time, level in CONTRACT["ducking"]["levels"]:
        assert fx.duck_level(time, spans) == pytest.approx(level, abs=1e-4), time


# ── Colour ────────────────────────────────────────────────────────────────────

def test_colour_controls_change_the_picture_as_calculated(studio, media):
    grey = studio.add(media["grey.png"])
    settings = [{"brightness": 40}, {"contrast": 60}, {"saturation": -100}, {"temperature": 100}, {"look": "sepia"}, {"look": "warm", "brightness": -20, "saturation": 30}]
    clips = [clip("asset", index * 400, 400, asset_id=grey["id"], effects=item) for index, item in enumerate([{}, *settings])]
    path = studio.output(studio.render(studio.save(_timeline(studio), visual=clips)["id"]))
    for index, item in enumerate([{}, *settings]):
        matrix = fx.colour_matrix(Effects(**item)) or fx._IDENTITY
        for x, source in ((0.25, (150, 150, 150)), (0.75, (200, 60, 60))):
            expected = [min(255, max(0, sum(row[k] * source[k] for k in range(3)) + row[3] * 255)) for row in matrix]
            assert is_colour(pixel(path, index * 0.4 + 0.2, x), expected, 7), (item, x, pixel(path, index * 0.4 + 0.2, x), expected)


# ── Placement and motion ──────────────────────────────────────────────────────

def test_position_scale_and_opacity(studio, media):
    halves, yellow = studio.add(media["halves.png"]), studio.add(media["yellow.webp"])
    small = {"placement": {"scale": 0.5, "x": 25, "y": 25}}
    large = {"placement": {"scale": 2, "x": 50, "y": 0}}
    timeline = _timeline(studio)
    timeline["tracks"].insert(1, _overlay([
        clip("asset", 0, 500, asset_id=halves["id"], effects=small),
        clip("asset", 500, 500, asset_id=halves["id"], effects=large),
        clip("asset", 1000, 500, asset_id=halves["id"], effects={"opacity": 0.5}),
        clip("asset", 1500, 500, asset_id=halves["id"], effects={"placement": {"scale": 2, "x": 100, "y": 100}}),
        clip("asset", 2000, 500, asset_id=halves["id"], effects={"placement": {"scale": 0.1, "x": 100, "y": 0}}),
    ]))
    path = studio.output(studio.render(studio.save(timeline, visual=[])["id"]))  # Warns, but renders.
    timeline = studio.call("GET", "/timelines/1")
    timeline["tracks"][0]["clips"] = [clip("asset", 0, 2500, asset_id=yellow["id"])]
    path = studio.output(studio.render(studio.save(timeline)["id"]))
    # Half size, moved a quarter right and down: covers 50–100% of both axes.
    assert is_colour(pixel(path, 0.2, 0.47, 0.75), YELLOW) and is_colour(pixel(path, 0.2, 0.55, 0.75), RED) and is_colour(pixel(path, 0.2, 0.95, 0.75), BLUE)
    assert is_colour(pixel(path, 0.2, 0.55, 0.47), YELLOW) and is_colour(pixel(path, 0.2, 0.55, 0.52), GREEN)
    # Double size, moved half a frame right: its centre line is at the right edge.
    assert is_colour(pixel(path, 0.7, 0.05), RED) and is_colour(pixel(path, 0.7, 0.95), RED) and is_colour(pixel(path, 0.7, 0.5, 0.05), RED)
    assert is_colour(pixel(path, 1.2, 0.25), (255, 128, 0)) and is_colour(pixel(path, 1.2, 0.75), (128, 128, 128))
    # Twice the size and a whole frame away: only its top left quarter remains, in the lower right.
    assert is_colour(pixel(path, 1.7, 0.25, 0.25), YELLOW) and is_colour(pixel(path, 1.7, 0.75, 0.75), RED) and is_colour(pixel(path, 1.7, 0.75, 0.53), GREEN)
    # Entirely outside the frame: nothing is left behind at the edge.
    assert is_colour(pixel(path, 2.2, 0.99), YELLOW)


def _edge(path, seconds: float) -> float:
    """Where red turns to blue on the middle line, in percent."""
    raw = ffmpeg("-ss", f"{seconds:.3f}", "-i", str(path), "-frames:v", "1", "-vf", "crop=iw:2:0:ih/2,scale=1280:1:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")
    return sum(raw[i * 3] > raw[i * 3 + 2] for i in range(1280)) / 12.8


def _band(path, seconds: float) -> float:
    """The height of the green band at the top, in percent."""
    raw = ffmpeg("-ss", f"{seconds:.3f}", "-i", str(path), "-frames:v", "1", "-vf", "crop=2:ih:iw/4:0,scale=1:720:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")
    return sum(raw[i * 3 + 1] > 128 for i in range(720)) / 7.2


def test_zoom_and_pan_follow_the_clip_across_chunks(studio, media):
    halves, red = studio.add(media["halves.png"]), studio.add(media["red.png"])
    timeline = _timeline(studio)
    pan = {"placement": {"scale": 1.5, "x": 20}, "move_to": {"scale": 1.5, "x": -20}, "easing": "linear"}
    zoom = {"placement": {"scale": 1}, "move_to": {"scale": 1.25}, "easing": "smooth"}
    timeline["tracks"][0]["clips"] = [clip("asset", 0, 4000, asset_id=halves["id"], effects=pan), clip("asset", 4000, 2000, asset_id=halves["id"], effects=zoom)]
    # Short clips on another track force the long one to be rendered in several chunks.
    timeline["tracks"].insert(1, _overlay([clip("asset", index * 200, 200, asset_id=red["id"], effects={"placement": {"scale": 0.1, "y": 45}}) for index in range(20)]))
    saved = studio.save(timeline)
    with session.SessionLocal() as db:
        plan = render.build_plan(db.get(ProductionTimeline, saved["id"]), RenderRequest(), db)
    assert len(render.split_chunks(plan)) > 2
    path = studio.output(studio.render(saved["id"]))
    positions = [_edge(path, second) for second in (0, 1, 2, 3, 3.95)]
    assert positions == pytest.approx([70, 60, 50, 40, 30.5], abs=0.4), "the pan is even and does not restart at chunk borders"
    # Zooming from the centre by s moves the band's edge from 10% to 50 - 40s percent; smooth easing is slow at both ends.
    bands = [_band(path, second) for second in (4, 4.5, 5, 5.5, 5.95)]
    eased = [p * p * (3 - 2 * p) for p in (0, 0.25, 0.5, 0.75, 0.975)]
    assert bands == pytest.approx([50 - 40 * (1 + 0.25 * p) for p in eased], abs=0.5)
    assert _edge(path, 5.5) == pytest.approx(50, abs=0.3)


def test_video_can_be_graded_moved_and_held(studio, media):
    blue = studio.add(media["blue.mp4"])
    moving = {"placement": {"scale": 0.5}, "move_to": {"scale": 1}, "easing": "linear", "saturation": -100}
    saved = studio.save(_timeline(studio, fps=25), visual=[clip("asset", 0, 2000, asset_id=blue["id"], effects=moving)])
    path = studio.output(studio.render(saved["id"]))
    assert is_colour(pixel(path, 0, 0.2), BLACK) and is_colour(pixel(path, 1.96, 0.04), (18, 18, 18), 6)
    assert is_colour(pixel(path, 0, 0.3), (18, 18, 18), 6), "a pure blue picture becomes its own luminance"


# ── Dissolve ──────────────────────────────────────────────────────────────────

def test_dissolve_replaces_grains_and_ends_exactly(studio, media):
    red, blue, halves = (studio.add(media[name]) for name in ("red.png", "blue.mp4", "halves.png"))
    dissolve = {"transition": "dissolve"}
    saved = studio.save(_timeline(studio), visual=[
        clip("asset", 0, 1000, asset_id=red["id"]),
        clip("asset", 1000, 2000, asset_id=blue["id"], crossfade_ms=1000, effects=dissolve),
        # The mask also has to fit a picture that is moved, scaled, and faded.
        clip("asset", 3000, 1000, asset_id=halves["id"], crossfade_ms=400, fade_out_ms=400, effects={**dissolve, "placement": {"scale": 0.5, "x": 25}, "opacity": 0.8}),
    ])
    path = studio.output(studio.render(saved["id"]))
    assert is_colour(pixel(path, 0.95), RED) and is_colour(pixel(path, 2.05), BLUE)
    for second, share in ((1.25, 0.1875), (1.5, 0.5), (1.75, 0.8125)):
        average = _frame(path, second, (1, 1))
        assert average[2] / 255 == pytest.approx(share, abs=0.05), second
    raw = _frame(path, 1.5, (320, 180))
    pure = sum(max(raw[i], raw[i + 2]) > 200 and min(raw[i], raw[i + 2]) < 55 for i in range(0, len(raw), 3)) / (320 * 180)
    assert pure > 0.35, "grains are mostly one picture or the other, unlike a crossfade"
    assert is_colour(pixel(path, 3.5, 0.6), (204, 0, 0), 12) and is_colour(pixel(path, 3.5, 0.2), BLACK, 10)


# ── Titles ────────────────────────────────────────────────────────────────────

def test_titles_are_drawn_in_place_over_the_picture(studio, media):
    blue = studio.add(media["halves.png"])
    lower = {"preset": "lower_third", "font": "Georgia", "size": 60, "align": "left", "anchor": "bottom", "x": 10, "y": 90, "width": 60, "background": "box", "background_color": "#000000", "background_opacity": 1}
    title = {"preset": "title", "font": "Arial", "size": 120, "bold": True}
    timeline = _timeline(studio)
    timeline["tracks"].insert(1, _overlay([
        clip("text", 0, 1000, text="Jane Doe\nHistorian", text_style=lower),
        clip("text", 1000, 1000, text="PARTITION", text_style=title, fade_in_ms=500),
        clip("text", 2500, 500, text="تقسیم ہند {\\an1}, 100%", text_style={"preset": "caption", "size": 90}),
    ]))
    saved = studio.save(timeline, visual=[clip("asset", 0, 3500, asset_id=blue["id"])])
    assert saved["issues"] == [] and saved["tracks"][1]["clips"][0]["text_style"]["detail_size"] == 60
    path = studio.output(studio.render(saved["id"]))

    left, right, top, bottom = _ink(path, 0.5)
    assert left == pytest.approx(10, abs=0.9) and 17 < right < 26 and 80 < top < bottom <= 90.5
    size = 60 / 1080 * 720
    pad_x, pad_y = size * 0.35 / 1280, size * 0.14 / 720
    assert is_colour(pixel(path, 0.5, 0.1 - pad_x + 0.004, 0.87), BLACK) and is_colour(pixel(path, 0.5, 0.1 - pad_x - 0.006, 0.87), RED), "the box is padded"
    assert is_colour(pixel(path, 0.5, 0.12, 0.9 + pad_y + 0.01), RED) and is_colour(pixel(path, 0.5, 0.7, 0.87), BLUE)

    left, right, top, bottom = _ink(path, 1.8)
    assert (left + right) / 2 == pytest.approx(50, abs=1) and (top + bottom) / 2 == pytest.approx(50, abs=2)
    assert _ink(path, 1.1) is None and _ink(path, 2.2) is None and _ink(path, 2.75) is not None and _ink(path, 3.2) is None


def test_letters_have_no_dark_edges(studio, tmp_path):
    from app.services import graphics
    from app.core.config import settings
    settings.media_dir = str(tmp_path / "stills")
    try:
        still = graphics.render_still(titles.text_ass("WWW", TextStyle(size=200), 640, 360), 640, 360, transparent=True)
    finally:
        settings.media_dir = ""
    raw = ffmpeg("-f", "lavfi", "-i", "color=white:s=640x360", "-i", str(still), "-filter_complex", "overlay=format=gbrp,format=gray", "-frames:v", "1", "-f", "rawvideo", "-")
    assert min(raw) >= 250, "white letters on white must be invisible"
    alpha = ffmpeg("-i", str(still), "-vf", "alphaextract,format=gray", "-frames:v", "1", "-f", "rawvideo", "-")
    assert max(alpha) == 255 and min(alpha) == 0


def test_box_opacity_and_enlarged_titles(studio, media):
    yellow = studio.add(media["yellow.webp"])
    box = {"size": 100, "background": "box", "background_color": "#0000ff", "background_opacity": 0.5, "font": "Arial"}
    timeline = _timeline(studio)
    timeline["tracks"].insert(1, _overlay([clip("text", 0, 500, text="I       I", text_style=box), clip("text", 500, 500, text="I       I", text_style=box, effects={"placement": {"scale": 2}})]))
    path = studio.output(studio.render(studio.save(timeline, visual=[clip("asset", 0, 1000, asset_id=yellow["id"])])["id"]))
    assert is_colour(pixel(path, 0.2), (128, 128, 128)) and is_colour(pixel(path, 0.2, 0.05), YELLOW)
    small, large = _ink(path, 0.2, 200), _ink(path, 0.7, 200)
    assert (large[1] - large[0]) / (small[1] - small[0]) == pytest.approx(2, abs=0.15)


def test_historical_timeline_highlights_the_period(studio):
    years = {"start": 1900, "end": 2000, "from_year": 1925, "to_year": 1950}
    style = {"preset": "history", "size": 48, "y": 80, "background_color": "#ff0000", "history": years}
    saved = studio.save(_timeline(studio), visual=[clip("text", 0, 500, text="Between the wars", text_style=style)])
    path = studio.output(studio.render(saved["id"]))
    # The bar spans 8–92% of the width, so 25 years are 21% of it.
    for x, expected in ((0.27, BLACK), (0.31, RED), (0.48, RED), (0.52, BLACK)):
        assert is_colour(pixel(path, 0.2, x, 0.795), expected, 30), x
    left, right, top, bottom = _ink(path, 0.2, 60)
    assert left == pytest.approx(8, abs=1) and right == pytest.approx(92, abs=1) and top < 78 and bottom > 82


def test_years_are_labelled_and_crowded_labels_dropped():
    def labels(**years):
        return [line.rsplit("}", 1)[1] for line in titles.text_ass("x", TextStyle(preset="history", history=HistoryRange(**years)), 1920, 1080).splitlines() if ",Label," in line and line.startswith("Dialogue")]
    assert labels(start=-500, end=500, from_year=-44, to_year=-44) == ["500 BCE", "500", "44 BCE"]
    assert labels(start=1900, end=2000, from_year=1900, to_year=1905) == ["2000", "1900 – 1905"]
    assert labels(start=1900, end=2000, from_year=1999, to_year=1999) == ["1900", "1999"]


# ── Sound and chapters ────────────────────────────────────────────────────────

def test_track_volume_and_ducking_under_narration(studio, media):
    tone, voice = studio.add(media["tone.wav"]), studio.add(media["blue.mp4"])
    timeline = _timeline(studio)
    timeline["tracks"] += [
        {"uid": "audio-music", "kind": "audio", "name": "Music", "role": "music", "duck": True, "clips": [clip("asset", 0, 4000, asset_id=tone["id"])]},
        {"uid": "audio-voice", "kind": "audio", "name": "Narration", "role": "narration", "volume": 0.5, "clips": [clip("asset", 1500, 1000, asset_id=voice["id"])]},
    ]
    path = studio.output(studio.render(studio.save(timeline)["id"]))
    before, during, after = (loudness(path, start, 0.5, 440) for start in (0.3, 1.75, 3.2))
    assert during == pytest.approx(before - 12, abs=1) and after == pytest.approx(before, abs=0.5)
    quiet = loudness(path, 1.75, 0.5, 1000)

    saved = studio.call("GET", "/timelines/1")
    assert (saved["tracks"][3]["duck"], saved["tracks"][4]["role"], saved["tracks"][4]["volume"]) == (True, "narration", 0.5)
    saved["tracks"][3]["duck"], saved["tracks"][4]["volume"] = False, 1
    path = studio.output(studio.render(studio.save(saved)["id"]))
    assert loudness(path, 1.75, 0.5, 440) == pytest.approx(before, abs=0.5) and loudness(path, 1.75, 0.5, 1000) == pytest.approx(quiet + 6, abs=0.5)


def test_chapters_are_written_to_the_finished_file(studio, media):
    red, tone = studio.add(media["red.png"]), studio.add(media["tone.wav"])
    timeline = _timeline(studio)
    timeline["chapters"] = [{"uid": "chapter-2", "title": "تقسیم; a=b #1 \\ x\\", "start_ms": 2000}, {"uid": "chapter-1", "title": "Origins", "start_ms": 500}, {"uid": "chapter-3", "title": "Beyond the end", "start_ms": 9000}]
    saved = studio.save(timeline, visual=[clip("asset", 0, 3000, asset_id=red["id"])], audio=[clip("asset", 0, 3000, asset_id=tone["id"])])
    assert [row["title"] for row in saved["chapters"]] == ["Origins", "تقسیم; a=b #1 \\ x\\", "Beyond the end"]
    job = studio.render(saved["id"])
    found = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(studio.output(job))], capture_output=True).stdout)["chapters"]
    assert [(row["tags"]["title"], round(float(row["start_time"]), 2), round(float(row["end_time"]), 2)) for row in found] == [("Main timeline", 0, 0.5), ("Origins", 0.5, 2), ("تقسیم; a=b #1 \\ x", 2, 3)]
    assert job["output"]["chapters"] == 3 and abs(job["output"]["duration_ms"] - 3000) < 60
    assert "chapters" not in studio.render(saved["id"], kind="preview")["output"]


def test_maps_stay_sharp_and_can_move(studio, client):
    geo = client.post(f"/api/v1/geo/projects/{studio.project_id}/scenes", headers=HEADERS, json={"name": "Map", "center_lat": 20, "center_lon": 78, "zoom": 5}).json()
    client.post(f"/api/v1/geo/scenes/{geo['id']}/markers?project_id={studio.project_id}", headers=HEADERS, json={"label": "Delhi", "latitude": 28.6, "longitude": 77.2})
    assert studio.call("GET", "/sources")["geo_scenes"][0]["places"] == ["Delhi"]
    zoom = {"placement": {"scale": 1}, "move_to": {"scale": 1.4}}
    saved = studio.save(_timeline(studio), visual=[clip("geo_scene", 0, 1000, geo_scene_id=geo["id"]), clip("geo_scene", 1000, 1000, geo_scene_id=geo["id"], crossfade_ms=500, effects={**zoom, "transition": "dissolve"})])
    with session.SessionLocal() as db:
        plan = render.build_plan(db.get(ProductionTimeline, saved["id"]), RenderRequest(), db)
    assert plan.visuals[0].still_size(plan) == (1280, 720) and plan.visuals[1].still_size(plan) == (1792, 1008)
    path = studio.output(studio.render(saved["id"]))
    assert is_colour(pixel(path, 1.9), (0x25, 0x35, 0x32), 6)
