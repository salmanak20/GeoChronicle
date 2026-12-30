"""The eight templates that come with GeoChronicle.

Each one is a working timeline: tracks for footage, titles, narration, and music, section headings with
chapters, and maps with camera moves. None refers to a media file, because there is none to refer to.
"""
from dataclasses import dataclass, field
from functools import lru_cache

from app.schemas.production import Effects, TextStyle
from app.schemas.template import TemplateDocument, TemplateSave


@dataclass(frozen=True)
class Section:
    title: str
    seconds: int
    map: str | None = None  # Shown for the whole section. Without one the section waits for footage.
    extras: tuple[tuple[str, str, int], ...] = ()  # (title style, text, start in seconds)


@dataclass(frozen=True)
class Look:
    """How titles and pictures appear."""

    title_font: str
    text_font: str
    accent: str
    on_accent: str
    text: str = "#ffffff"
    bold: bool = False
    heading: str = "center"  # Or "lower": at the lower left.
    look: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Design:
    id: str
    name: str
    category: str
    description: str
    look: Look
    title: str
    sections: tuple[Section, ...]
    maps: dict[str, tuple[str, list[tuple]]] = field(default_factory=dict)  # key: (name, [(seconds, lat, lon, zoom[, path])])
    aspect: str = "16:9"
    style: str = "hybrid"
    fps: int = 30
    transition: str = "crossfade"
    transition_ms: int = 700
    picture_ms: int = 6000
    music: float = 0.45
    ambience: bool = False
    subtitles: dict = field(default_factory=dict)
    title_seconds: int = 6


def _styles(look: Look) -> dict[str, dict]:
    base = {"color": look.text, "background_color": look.accent}
    lower = {"align": "left", "anchor": "bottom", "x": 7, "y": 88, "width": 70, "background": "box", "color": look.on_accent, "background_opacity": 0.92}
    return {
        "title": {**base, "preset": "title", "font": look.title_font, "size": 118, "detail_size": 40, "bold": look.bold},
        "heading": {**base, "preset": "heading", "font": look.title_font, "size": 84, "bold": look.bold, **(lower if look.heading == "lower" else {})},
        "lower_third": {**base, "preset": "lower_third", "font": look.text_font, "size": 52, "detail_size": 68, "bold": True, **lower, "width": 55},
        "location": {**base, "preset": "location", "font": look.text_font, "size": 46, "detail_size": 75, "bold": True, **lower, "anchor": "top", "y": 9, "width": 60},
        "date": {**base, "preset": "date", "font": look.title_font, "size": 64, "italic": not look.bold, "bold": look.bold, "align": "right", "anchor": "top", "x": 94, "y": 9, "width": 60, "background": "outline", "background_color": "#000000"},
        "caption": {**base, "preset": "caption", "font": look.text_font, "size": 44, "detail_size": 100, "anchor": "bottom", "y": 90, "width": 70, "background": "outline", "background_color": "#000000"},
        "history": {**base, "preset": "history", "font": look.text_font, "size": 50, "detail_size": 62, "y": 82, "history": {"start": 1800, "end": 2000, "from_year": 1900, "to_year": 1950}},
    }


def _build(design: Design) -> TemplateSave:
    styles = _styles(design.look)
    effects = Effects(**design.look.look, transition=design.transition if design.transition != "none" else "crossfade").model_dump()
    titles: list[dict] = []
    labels: list[dict] = []  # Dates, places, and names can appear together with a heading.
    pictures: list[dict] = []
    chapters: list[dict] = []

    def add_text(style: str, text: str, start: float, seconds: float) -> None:
        look = dict(styles[style])
        if style == "history":
            text, *years = text.split("|")
            look["history"] = dict(zip(("start", "end", "from_year", "to_year"), map(int, years)))
        (titles if style in ("title", "heading") else labels).append({"kind": "text", "label": text.split("\n")[0].replace("{project}", design.name), "text": text, "start_ms": round(start * 1000), "duration_ms": round(seconds * 1000), "fade_in_ms": 400, "fade_out_ms": 400, "text_style": look})

    clock, used_map = 0.0, None
    for index, section in enumerate(design.sections):
        chapters.append({"title": section.title, "start_ms": round(clock * 1000)})
        opening = design.title_seconds if index == 0 else 0
        if opening:
            add_text("title", design.title, 0.5, opening - 0.5)
        add_text("heading", section.title, clock + opening + 0.5, 4)
        for style, text, at in section.extras:
            add_text(style, text, clock + opening + at, 5)
        length = opening + section.seconds
        if section.map:
            joined = used_map == index - 1 and design.transition != "none"
            pictures.append({"kind": "map", "map": section.map, "label": design.maps[section.map][0], "start_ms": round(clock * 1000), "duration_ms": length * 1000, "effects": effects, **({"crossfade_ms": design.transition_ms} if joined else {})})
            used_map = index
        clock += length

    maps = []
    for key, (name, stops) in design.maps.items():
        frames = [{"time_ms": round(seconds * 1000), "lat": lat, "lon": lon, "zoom": zoom, "bearing": 0, "easing": "smooth", "path": path[0] if path else "direct"} for seconds, lat, lon, zoom, *path in stops]
        maps.append({"key": key, "name": name, "center_lat": stops[-1][1], "center_lon": stops[-1][2], "zoom": stops[-1][3], "camera": {"keyframes": frames} if len(frames) > 1 else None})
    tracks = [
        {"kind": "visual", "name": "Footage and maps", "clips": pictures}, {"kind": "visual", "name": "Overlays"}, {"kind": "visual", "name": "Labels", "clips": labels}, {"kind": "visual", "name": "Titles", "clips": titles},
        {"kind": "audio", "name": "Narration", "role": "narration"}, {"kind": "audio", "name": "Music", "role": "music", "duck": True, "volume": design.music},
        *([{"kind": "audio", "name": "Ambience", "volume": 0.6, "duck": True}] if design.ambience else []), {"kind": "subtitle", "name": "Subtitles"},
    ]
    return TemplateSave(name=design.name, description=design.description, category=design.category, document=TemplateDocument(
        settings={"aspect_ratio": design.aspect, "visual_style": design.style, "export": {"resolution": "1080p", "fps": design.fps, "quality": "standard"}, "subtitles": design.subtitles},
        maps=maps, tracks=tracks, chapters=chapters,
        defaults={"text_styles": {name: TextStyle(**style) for name, style in styles.items()}, "transition": design.transition, "transition_ms": design.transition_ms if design.transition != "none" else 0, "picture_ms": design.picture_ms, "look": effects},
    ))


WORLD = [(0, 25, -5, 1.7), (12, 25, 25, 1.9)]

DESIGNS = (
    Design(
        "historical-documentary", "Historical Documentary", "History", "A classic long-form structure with serif titles, warm pictures, and slow dissolves. Opens on a map and leaves room for footage in every section.",
        Look("Georgia", "Segoe UI", "#c4a568", "#201e18", text="#f5efe0", look={"look": "warm"}), "{project}\n{topic}",
        (Section("Prologue", 10, "opening"), Section("The World Before", 20, "setting", (("location", "Where it began", 6),)), Section("The Turning Point", 25, None, (("date", "Date of the event", 6),)), Section("What Followed", 25), Section("Legacy", 15, "opening")),
        {"opening": ("Opening map", [(0, 30, 20, 1.8), (14, 38, 28, 3.4)]), "setting": ("Setting", [(0, 38, 28, 3.4), (16, 41, 29, 5)])}, style="cinematic", fps=24, transition="dissolve", transition_ms=1200, picture_ms=8000, ambience=True,
    ),
    Design(
        "geopolitical-analysis", "Geopolitical Analysis", "Analysis", "A structured argument: the question, the players, their interests, and what may happen next. Clean type and restrained, cooler pictures.",
        Look("Segoe UI Semibold", "Segoe UI", "#4f8fc0", "#0b1720", heading="lower", look={"look": "cool"}), "{project}\nAnalysis",
        (Section("The Question", 12, "world"), Section("The Players", 25, "theatre", (("lower_third", "Actor\nPosition and aim", 6),)), Section("Interests and Pressure", 25), Section("Scenarios", 25, None, (("caption", "Scenario 1", 6),)), Section("What to Watch", 12, "world")),
        {"world": ("World overview", WORLD), "theatre": ("Region in question", [(0, 30, 45, 2.6), (14, 32, 45, 4.2)])}, transition="crossfade", transition_ms=600,
    ),
    Design(
        "country-profile", "Country Profile", "Geography", "Introduces one country: where it lies, its past, its people, and its economy. Each map flies in from the wider region.",
        Look("Constantia", "Candara", "#6fae8d", "#0f1d17"), "{project}\nCountry profile",
        (Section("Location", 18, "approach", (("location", "Capital city", 6),)), Section("History in Brief", 25, None, (("history", "Key period|1800|2000|1900|1950", 6),)), Section("People and Culture", 20), Section("Economy", 20, None, (("caption", "Key figure", 6),)), Section("Its Place in the World", 15, "neighbours")),
        {"approach": ("Approach", [(0, 20, 10, 1.7), (16, 30, 31, 4.8, "fly")]), "neighbours": ("Neighbours", [(0, 30, 31, 4.8), (12, 28, 35, 3.4)])}, style="hybrid", transition="crossfade", transition_ms=800,
    ),
    Design(
        "historical-timeline", "Historical Timeline", "History", "Moves through dated events in order. Every section has its date and a highlighted position on a bar of years.",
        Look("Palatino Linotype", "Segoe UI", "#d08c4a", "#22150a", text="#fff6ea"), "{project}\nA timeline",
        (
            Section("Beginnings", 14, "span", (("history", "Beginnings|1700|2000|1700|1750", 6),)), Section("Growth", 16, None, (("date", "1750", 1), ("history", "Growth|1700|2000|1750|1850", 6))),
            Section("Crisis", 16, None, (("date", "1850", 1), ("history", "Crisis|1700|2000|1850|1920", 6))), Section("Renewal", 16, None, (("date", "1920", 1), ("history", "Renewal|1700|2000|1920|1970", 6))),
            Section("Today", 12, "span", (("history", "Today|1700|2000|1970|2000", 6),)),
        ),
        {"span": ("Where it happened", [(0, 40, 15, 2.6), (14, 44, 18, 3.6)])}, transition="crossfade", transition_ms=1000,
    ),
    Design(
        "border-changes", "Border Changes", "Geography", "Map after map of the same area with slow dissolves, so that changing borders can be compared. Draw each period's borders on its map.",
        Look("Cambria", "Segoe UI", "#c4a568", "#201e18", heading="lower"), "{project}\nHow the borders moved",
        (Section("The Region Today", 12, "area"), Section("The First Borders", 16, "before", (("date", "Year", 6),)), Section("The Border Moves", 16, "change", (("date", "Year", 6),)), Section("After the Change", 16, "after", (("date", "Year", 6),)), Section("What Remains", 12, "area")),
        {"area": ("The region", [(0, 48, 14, 3.2), (12, 49, 16, 4)]), "before": ("Before", [(0, 49, 16, 4), (14, 49, 16, 4.4)]), "change": ("The change", [(0, 49, 16, 4.4), (14, 50, 19, 4.8)]), "after": ("After", [(0, 50, 19, 4.8), (14, 49, 16, 4)])},
        style="animated_maps", transition="dissolve", transition_ms=1500,
    ),
    Design(
        "conflict-history", "Conflict History", "History", "Causes, escalation, main phases, and aftermath of a conflict. Muted pictures and firm cuts keep the tone sober.",
        Look("Franklin Gothic Medium", "Segoe UI", "#a8463d", "#ffffff", bold=True, look={"look": "faded", "contrast": 10}), "{project}\nHistory of a conflict",
        (Section("Causes", 18, "theatre"), Section("Escalation", 18, None, (("date", "Date", 6),)), Section("The Main Phases", 30, "front", (("location", "Location", 6), ("date", "Date", 14))), Section("The Human Cost", 20, None, (("caption", "Source of the figures", 6),)), Section("Aftermath", 15, "theatre")),
        {"theatre": ("Theatre", [(0, 45, 20, 2.8), (14, 48, 28, 4)]), "front": ("Main front", [(0, 48, 28, 4), (12, 50, 33, 5), (26, 47, 36, 5, "fly")])}, fps=25, transition="none", transition_ms=0, music=0.35, ambience=True,
    ),
    Design(
        "geographic-explainer", "Geographic Explainer", "Geography", "Short and map-led: poses a question, shows the place from several distances, and answers it. Suits channels that explain the world with maps.",
        Look("Trebuchet MS", "Trebuchet MS", "#e0b84c", "#1d1a10", bold=True, heading="lower"), "{project}\n{topic}",
        (Section("The Question", 8, "world"), Section("Where Is It?", 12, "zoom", (("location", "Place name", 6),)), Section("Why It Matters", 16, "around"), Section("The Answer", 14, "zoom_out")),
        {"world": ("World", WORLD), "zoom": ("Zoom in", [(0, 25, 25, 1.9), (9, 12.6, 43.3, 5.5, "fly")]), "around": ("Around the place", [(0, 12.6, 43.3, 5.5), (8, 14, 48, 4.6), (15, 20, 39, 4.6)]), "zoom_out": ("The big picture", [(0, 20, 39, 4.6), (12, 25, 45, 2.4)])},
        style="animated_maps", transition="crossfade", transition_ms=500, picture_ms=4000, title_seconds=4, subtitles={"font_size": 52, "background": "box"},
    ),
    Design(
        "news-analysis", "News Analysis", "Analysis", "Vertical and brisk for phones: what happened, the background, and why it matters, in about a minute and a half. Large boxed subtitles.",
        Look("Bahnschrift", "Bahnschrift", "#d8453a", "#ffffff", bold=True, heading="lower"), "{project}\nExplained",
        (Section("What Happened", 14, "place", (("location", "Place\nDate", 6),)), Section("The Background", 20), Section("Reactions", 18, None, (("lower_third", "Name\nRole", 6),)), Section("Why It Matters", 16, "place")),
        {"place": ("Where it happened", [(0, 31, 35, 3), (8, 31.8, 35.2, 5.5, "fly")])}, aspect="9:16", transition="none", transition_ms=0, picture_ms=4000, title_seconds=4, music=0.3, subtitles={"font_size": 60, "background": "box", "position": "bottom"},
    ),
)


@lru_cache(maxsize=1)
def built_in() -> dict[str, TemplateSave]:
    return {design.id: _build(design) for design in DESIGNS}
