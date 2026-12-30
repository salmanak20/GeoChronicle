"""Browse, save, and use timeline templates."""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import GeoLayer, GeoScene, ProductionTimeline, Project, TimelineTemplate
from app.schemas.production import Chapter, TrackIn, TimelineSave
from app.schemas.template import FORMAT, VERSION, TemplateDocument, TemplateSave
from app.services import timeline as timelines
from app.services.builtin_templates import built_in
from app.services.geo import DEFAULT_LAYERS, MAX_SCENES_PER_PROJECT
from app.services.media import MediaError

MAX_TEMPLATES = 200


def _row(template_id: str, db: Session) -> TimelineTemplate:
    row = db.get(TimelineTemplate, int(template_id)) if template_id.isdigit() and len(template_id) < 12 else None
    if row is None:
        raise MediaError("template_not_found", "This template was not found.", 404)
    return row


def find(template_id: str, db: Session) -> TemplateSave:
    if template_id in built_in():
        return built_in()[template_id]
    row = _row(template_id, db)
    return TemplateSave(name=row.name, description=row.description, category=row.category, document=row.document)


def out(template_id: str, template: TemplateSave, updated_at: datetime | None = None, *, full: bool = False) -> dict:
    document = template.document
    length = max((clip.start_ms + clip.duration_ms for track in document.tracks for clip in track.clips), default=0)
    summary = {
        "id": template_id, "name": template.name, "description": template.description, "category": template.category, "built_in": updated_at is None, "updated_at": updated_at,
        "aspect_ratio": document.settings.aspect_ratio, "resolution": document.settings.export.resolution, "fps": document.settings.export.fps, "duration_ms": length,
        "tracks": [track.name for track in document.tracks], "chapters": [chapter.title for chapter in document.chapters], "maps": len(document.maps),
    }
    return {**summary, "document": document.model_dump()} if full else summary


def listing(db: Session) -> list[dict]:
    rows = db.scalars(select(TimelineTemplate).order_by(TimelineTemplate.updated_at.desc(), TimelineTemplate.id.desc())).all()
    return [out(key, template) for key, template in built_in().items()] + [out(str(row.id), find(str(row.id), db), row.updated_at) for row in rows]


def detail(template_id: str, db: Session) -> dict:
    template = find(template_id, db)
    return out(template_id, template, None if template_id in built_in() else _row(template_id, db).updated_at, full=True)


def create(template: TemplateSave, db: Session) -> dict:
    if (db.scalar(select(func.count(TimelineTemplate.id))) or 0) >= MAX_TEMPLATES:
        raise MediaError("too_many_templates", f"At most {MAX_TEMPLATES} templates can be saved.")
    row = TimelineTemplate(name=template.name, description=template.description, category=template.category, document=template.document.model_dump())
    db.add(row)
    db.commit()
    return detail(str(row.id), db)


def _require_custom(template_id: str, db: Session) -> TimelineTemplate:
    if template_id in built_in():
        raise MediaError("template_built_in", "Built-in templates cannot be changed. Duplicate it and edit the copy.", 409)
    return _row(template_id, db)


def change(template_id: str, template: TemplateSave, db: Session) -> dict:
    row = _require_custom(template_id, db)
    row.name, row.description, row.category, row.document = template.name, template.description, template.category, template.document.model_dump()
    db.commit()
    db.refresh(row)
    return detail(template_id, db)


def duplicate(template_id: str, db: Session) -> dict:
    template = find(template_id, db)
    return create(template.model_copy(update={"name": f"{template.name[:112]} (copy)"}), db)


def remove(template_id: str, db: Session) -> None:
    db.delete(_require_custom(template_id, db))
    db.commit()


def to_file(template_id: str, db: Session) -> dict:
    return {"format": FORMAT, "version": VERSION, **find(template_id, db).model_dump()}


def from_timeline(timeline: ProductionTimeline, name: str, description: str, category: str, db: Session) -> TemplateSave:
    """Keep the structure and look of a timeline: tracks, titles, maps with cameras, chapters, and settings.

    Media, narration, and storyboard clips stay behind, because they belong to the project.
    """
    project = db.get(Project, timeline.project_id)
    maps: dict[int, dict] = {}
    tracks = []
    for track, clips in timelines.load_tracks(timeline, db):
        kept: list[dict] = []
        for clip in clips:
            scene = db.get(GeoScene, clip.geo_scene_id) if clip.kind == "geo_scene" and clip.geo_scene_id else None
            if clip.kind != "text" and scene is None:
                continue
            if scene and scene.id not in maps:
                maps[scene.id] = {"key": f"map-{len(maps) + 1}", "name": scene.name[:200], "center_lat": max(-85, min(85, scene.center_lat)), "center_lon": scene.center_lon, "zoom": min(18, scene.zoom), "camera": scene.camera}
            end = kept[-1]["start_ms"] + kept[-1]["duration_ms"] if kept else -1000
            # Its neighbour may have been left out, and a crossfade needs one.
            crossfade = clip.crossfade_ms if clip.start_ms - end <= 20 else 0
            kept.append({"kind": "map" if scene else "text", "map": maps[scene.id]["key"] if scene else None, "label": clip.label, "text": "" if scene else clip.text, "start_ms": clip.start_ms, "duration_ms": clip.duration_ms, "fade_in_ms": clip.fade_in_ms, "fade_out_ms": clip.fade_out_ms, "crossfade_ms": crossfade, "effects": clip.effects or {}, "text_style": clip.text_style})
        tracks.append({"kind": track.kind, "name": track.name, "role": track.role if track.kind == "audio" else "standard", "volume": track.volume, "duck": track.duck and track.kind == "audio", "clips": kept})
    document = TemplateDocument(
        settings={"aspect_ratio": project.aspect_ratio, "visual_style": project.visual_style, "export": timeline.export_settings, "subtitles": timeline.subtitle_style},
        maps=list(maps.values()), tracks=tracks, chapters=[{"title": row["title"], "start_ms": row["start_ms"]} for row in timeline.chapters or []], defaults=timeline.defaults or {},
    )
    return TemplateSave(name=name, description=description, category=category, document=document)


def _filled(text: str, project: Project) -> str:
    """Put the project's own words where the template asks for them. A line that ends up empty is dropped."""
    lines = [line.replace("{project}", project.name).replace("{topic}", project.topic or "") for line in text.split("\n")]
    return "\n".join(line for line in lines if line.strip())[:1000]


def add_timeline(project: Project, template: TemplateSave, db: Session) -> ProductionTimeline:
    """Create the template's maps and timeline in a project. The caller has not committed `project` yet if it is new."""
    document = template.document
    existing = db.scalar(select(func.count(GeoScene.id)).where(GeoScene.project_id == project.id)) or 0
    if existing + len(document.maps) > MAX_SCENES_PER_PROJECT:
        raise MediaError("scenes_limit", f"A project can hold at most {MAX_SCENES_PER_PROJECT} maps.")
    scenes = {}
    for item in document.maps:
        scene = GeoScene(project_id=project.id, name=item.name, center_lat=item.center_lat, center_lon=item.center_lon, zoom=item.zoom, aspect_ratio=project.aspect_ratio, camera=item.camera.model_dump() if item.camera else None)
        scene.layers = [GeoLayer(name=name, layer_type=kind, ordering=order, style_config=style) for order, (name, kind, style) in enumerate(DEFAULT_LAYERS)]
        db.add(scene)
        db.flush()
        scenes[item.key] = scene.id
    tracks = []
    for number, track in enumerate(document.tracks):
        clips = []
        for index, item in enumerate(track.clips):
            text = _filled(item.text, project) if item.kind == "text" else ""
            clip = item.model_copy(update={"text": text or item.label or "Title"}) if item.kind == "text" else item
            clips.append(clip.clip(f"template-{number:02d}-{index:04d}", scenes))
        tracks.append(TrackIn(uid=f"template-{number:02d}", kind=track.kind, name=track.name, role=track.role, volume=track.volume, duck=track.duck, clips=clips))
    row = ProductionTimeline(project_id=project.id, name=template.name, subtitle_style=document.settings.subtitles.model_dump(), export_settings=document.settings.export.model_dump(), defaults=document.defaults.model_dump())
    db.add(row)
    db.flush()
    chapters = [Chapter(uid=f"template-ch-{index:03d}", title=chapter.title, start_ms=chapter.start_ms) for index, chapter in enumerate(document.chapters)]
    timeline_id = row.id
    # The same checks and the same transaction as any other save: either everything is created or nothing.
    timelines.save_timeline(row, TimelineSave(revision=1, name=template.name, subtitle_style=document.settings.subtitles, export_settings=document.settings.export, tracks=tracks, chapters=chapters), db)
    return db.get(ProductionTimeline, timeline_id)
