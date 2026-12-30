"""Timeline persistence, project ownership, and render-readiness checks.

Structural mistakes (overlaps, foreign references, impossible trims) are rejected on save. Problems a
user can meet while editing (a deleted source, a crossfade with no neighbour) are reported as issues.
"""
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    GeoScene, MediaAsset, NarrationSegment, ProductionTimeline, ScriptDocument, Storyboard, StoryboardScene, TimelineClip, TimelineTrack,
)
from app.schemas.production import MAX_MEDIA_CLIPS, MAX_SUBTITLES, ClipIn, Effects, ExportSettings, SubtitleStyle, TextStyle, TimelineSave
from app.services import camera, fonts
from app.services.media import MediaError, is_available, thumbnail_path

REFERENCES = {"asset": "asset_id", "storyboard_scene": "storyboard_scene_id", "geo_scene": "geo_scene_id", "narration": "narration_segment_id"}
TRACK_KINDS = {"visual": {"asset", "storyboard_scene", "geo_scene", "text"}, "audio": {"asset", "narration"}, "subtitle": {"subtitle"}}
MAX_PLACES = 50  # Marker names offered as location labels, per map.
JOIN_TOLERANCE_MS = 20
TRIM_TOLERANCE_MS = 50
CLIP_FIELDS = ("uid", "kind", "asset_id", "storyboard_scene_id", "geo_scene_id", "narration_segment_id", "label", "text", "start_ms", "duration_ms",
               "source_in_ms", "volume", "muted", "fade_in_ms", "fade_out_ms", "crossfade_ms", "fit")


@dataclass
class Sources:
    """The project-owned content that a timeline refers to, loaded once per request."""

    assets: dict[int, MediaAsset]
    scenes: dict[int, StoryboardScene]
    geo: dict[int, GeoScene]
    narration: dict[int, NarrationSegment]
    maps_by_scene: dict[int, GeoScene]
    map_pictures: dict[int, MediaAsset]  # Pictures pinned to these maps.

    def lookup(self, field: str) -> dict:
        return {"asset_id": self.assets, "storyboard_scene_id": self.scenes, "geo_scene_id": self.geo, "narration_segment_id": self.narration}[field]


def load_sources(project_id: int, clips, db: Session) -> Sources:
    def ids(field: str) -> set[int]:
        return {value for clip in clips if (value := getattr(clip, field)) is not None}

    def fetch(statement, model, wanted: set[int]) -> dict:
        rows: dict = {}
        ordered = sorted(wanted)
        # SQLite limits bound parameters per statement.
        for start in range(0, len(ordered), 500):
            rows.update({row.id: row for row in db.scalars(statement.where(model.id.in_(ordered[start:start + 500]))).all()})
        return rows

    owned_scene = select(StoryboardScene).join(Storyboard).join(ScriptDocument).where(ScriptDocument.project_id == project_id)
    owned_narration = select(NarrationSegment).join(StoryboardScene).join(Storyboard).join(ScriptDocument).where(ScriptDocument.project_id == project_id)
    owned_geo = select(GeoScene).where(GeoScene.project_id == project_id)
    scenes = fetch(owned_scene, StoryboardScene, ids("storyboard_scene_id"))
    linked: dict[int, GeoScene] = {}
    if scenes:
        for row in db.scalars(owned_geo.where(GeoScene.storyboard_scene_id.is_not(None)).order_by(GeoScene.id)).all():
            linked.setdefault(row.storyboard_scene_id, row)
    geo = fetch(owned_geo, GeoScene, ids("geo_scene_id"))
    maps_by_scene = {key: row for key, row in linked.items() if key in scenes}
    return Sources(
        assets=fetch(select(MediaAsset).where(MediaAsset.project_id == project_id), MediaAsset, ids("asset_id")),
        scenes=scenes,
        geo=geo,
        narration=fetch(owned_narration, NarrationSegment, ids("narration_segment_id")),
        maps_by_scene=maps_by_scene,
        map_pictures=map_pictures(project_id, [*geo.values(), *maps_by_scene.values()], db),
    )


def map_pictures(project_id: int, maps: list[GeoScene], db: Session) -> dict[int, MediaAsset]:
    wanted = {row["asset_id"] for scene in maps for row in scene.overlays or []}
    rows = db.scalars(select(MediaAsset).where(MediaAsset.project_id == project_id, MediaAsset.id.in_(wanted))).all() if wanted else []
    return {asset.id: asset for asset in rows}


def _reject(code: str, message: str, status: int = 422) -> MediaError:
    return MediaError(code, message, status)


def _check_clip(clip: ClipIn, track_kind: str, sources: Sources) -> None:
    name = clip.label or "This clip"
    if clip.kind not in TRACK_KINDS[track_kind]:
        raise _reject("wrong_track", f"“{name}” cannot be placed on a {track_kind} track")
    allowed = {REFERENCES.get(clip.kind)}
    if clip.kind in ("storyboard_scene", "narration"):
        allowed.add("asset_id")  # An optional picture for the scene, or voice recording for the narration.
    if clip.kind == "subtitle":
        allowed.add("narration_segment_id")
    for field in REFERENCES.values():
        if getattr(clip, field) is not None and field not in allowed:
            raise _reject("invalid_reference", f"“{name}” has a reference that does not fit its type")
    if track_kind != "visual" and clip.crossfade_ms:
        raise _reject("invalid_transition", "Crossfades are only available between visual clips")
    if track_kind != "visual" and clip.effects != Effects():
        raise _reject("invalid_effects", "Picture effects are only available on visual clips")
    asset = sources.assets.get(clip.asset_id) if clip.asset_id else None
    if asset is None:
        return
    allowed_kinds = {"image", "video"} if track_kind == "visual" else {"audio", "video"}
    if asset.kind not in allowed_kinds or (track_kind == "audio" and not asset.has_audio):
        raise _reject("wrong_track", f"“{asset.name}” cannot be used on {'a visual' if track_kind == 'visual' else 'an audio'} clip")
    if clip.kind in ("asset", "narration") and asset.duration_ms is not None and clip.source_in_ms + clip.duration_ms > asset.duration_ms + TRIM_TOLERANCE_MS:
        raise _reject("invalid_trim", f"“{asset.name}” is trimmed past the end of its media")


def save_timeline(timeline: ProductionTimeline, payload: TimelineSave, db: Session) -> None:
    """Replace the timeline document in one transaction."""
    if payload.revision != timeline.revision:
        raise _reject("timeline_changed", "This timeline was changed elsewhere. Reload it before saving again.", 409)
    clips = [clip for track in payload.tracks for clip in track.clips]
    if len({track.uid for track in payload.tracks}) != len(payload.tracks) or len({clip.uid for clip in clips}) != len(clips):
        raise _reject("duplicate_ids", "Tracks and clips need unique IDs")
    subtitles = sum(clip.kind == "subtitle" for clip in clips)
    if subtitles > MAX_SUBTITLES or len(clips) - subtitles > MAX_MEDIA_CLIPS:
        raise _reject("too_many_clips", f"A timeline can hold {MAX_MEDIA_CLIPS} media clips and {MAX_SUBTITLES} subtitles")

    if len({chapter.uid for chapter in payload.chapters}) != len(payload.chapters):
        raise _reject("duplicate_ids", "Chapters need unique IDs")

    sources = load_sources(timeline.project_id, clips, db)
    known = {clip.uid: clip for clip in db.scalars(select(TimelineClip).where(TimelineClip.timeline_id == timeline.id)).all()}
    rows: list[TimelineClip] = []
    for track in payload.tracks:
        previous: ClipIn | None = None
        for clip in sorted(track.clips, key=lambda item: item.start_ms):
            if previous and clip.start_ms < previous.start_ms + previous.duration_ms:
                raise _reject("clips_overlap", f"“{clip.label or clip.text[:40] or 'A clip'}” overlaps another clip on “{track.name}”")
            previous = clip
            values = clip.model_dump()
            for field in REFERENCES.values():
                if values[field] is None or values[field] in sources.lookup(field):
                    continue
                stored = known.get(clip.uid)
                if stored is None or stored.kind != clip.kind or getattr(stored, field) not in (None, values[field]):
                    raise _reject("source_not_found", f"“{clip.label or 'A clip'}” refers to content that is not in this project")
                values[field] = None  # The source was deleted after this timeline was opened.
            _check_clip(clip, track.kind, sources)
            required = REFERENCES.get(clip.kind)
            if required and values[required] is None and clip.uid not in known:
                raise _reject("source_not_found", "A new clip needs existing project content")
            segment = sources.narration.get(values["narration_segment_id"]) if clip.kind == "narration" else None
            if segment:
                values["text"] = segment.text
            rows.append(TimelineClip(timeline_id=timeline.id, track_uid=track.uid, **values))

    db.execute(delete(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id))
    db.expunge_all()
    db.add_all([TimelineTrack(timeline_id=timeline.id, uid=track.uid, kind=track.kind, name=track.name, position=index, hidden=track.hidden, muted=track.muted, locked=track.locked, volume=track.volume, role=track.role, duck=track.duck) for index, track in enumerate(payload.tracks)])
    db.flush()
    db.add_all(rows)
    timeline = db.get(ProductionTimeline, timeline.id)
    timeline.name = payload.name
    timeline.subtitle_style = payload.subtitle_style.model_dump()
    timeline.export_settings = payload.export_settings.model_dump()
    timeline.chapters = [chapter.model_dump() for chapter in sorted(payload.chapters, key=lambda item: item.start_ms)]
    timeline.revision += 1
    db.commit()


def load_tracks(timeline: ProductionTimeline, db: Session) -> list[tuple[TimelineTrack, list[TimelineClip]]]:
    tracks = db.scalars(select(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).order_by(TimelineTrack.position)).all()
    clips = db.scalars(select(TimelineClip).where(TimelineClip.timeline_id == timeline.id).order_by(TimelineClip.start_ms)).all()
    return [(track, [clip for clip in clips if clip.track_uid == track.uid]) for track in tracks]


def find_issues(tracks: list[tuple[TimelineTrack, list[TimelineClip]]], sources: Sources) -> list[dict]:
    issues: list[dict] = []

    def add(severity: str, code: str, message: str, clip: TimelineClip | None = None) -> None:
        issues.append({"severity": severity, "code": code, "message": message, "clip_uid": clip.uid if clip else None})

    ends = {"visual": 0, "audio": 0, "subtitle": 0}
    for track, clips in tracks:
        if track.hidden or (track.kind == "audio" and track.muted):
            continue
        previous: TimelineClip | None = None
        for clip in clips:
            name = f"“{clip.label or clip.text[:40] or 'Untitled clip'}”"
            ends[track.kind] = max(ends[track.kind], clip.start_ms + clip.duration_ms)
            reference = REFERENCES.get(clip.kind)
            if reference and getattr(clip, reference) is None:
                if clip.kind == "narration":
                    add("warning", "source_missing", f"The narration segment behind {name} was deleted; its saved text is kept.", clip)
                else:
                    add("error", "source_missing", f"The source of {name} was deleted. Remove or replace this clip.", clip)
            asset = sources.assets.get(clip.asset_id) if clip.asset_id else None
            if asset and not is_available(asset):
                add("error", "media_missing", f"The media file “{asset.name}” is missing. Import it again and replace {name}.", clip)
            elif asset and clip.kind in ("asset", "narration") and asset.duration_ms is not None and clip.source_in_ms + clip.duration_ms > asset.duration_ms + TRIM_TOLERANCE_MS:
                add("error", "invalid_trim", f"{name} is trimmed past the end of its media.", clip)
            shown = sources.geo.get(clip.geo_scene_id) or sources.maps_by_scene.get(clip.storyboard_scene_id)
            pinned = [sources.map_pictures.get(row["asset_id"]) for row in (shown.overlays or [] if shown else []) if row.get("visible", True)]
            if any(picture is None or not is_available(picture) for picture in pinned):
                add("warning", "map_picture_missing", f"A picture on the map {name} is missing, so the map is shown without it.", clip)
            if clip.kind == "text" and (font := (clip.text_style or {}).get("font")) and not fonts.is_installed(font):
                add("warning", "font_missing", f"The font “{font}” used by {name} is not installed, so another font will be used.", clip)
            if clip.kind == "narration" and clip.asset_id is None:
                add("warning", "narration_silent", f"{name} has no voice recording attached, so it will be silent.", clip)
            if clip.crossfade_ms:
                touches = previous is not None and abs(previous.start_ms + previous.duration_ms - clip.start_ms) <= JOIN_TOLERANCE_MS
                if not touches:
                    add("error", "crossfade_gap", f"The crossfade into {name} needs a clip that ends exactly where it starts.", clip)
                elif clip.crossfade_ms > previous.duration_ms:
                    add("error", "crossfade_too_long", f"The crossfade into {name} is longer than the clip before it.", clip)
                elif previous.fade_out_ms:
                    add("error", "crossfade_conflict", f"The clip before {name} fades out. Remove that fade out or the crossfade.", clip)
            previous = clip
    if not any(ends.values()):
        add("error", "empty_timeline", "Add at least one clip before rendering.")
    elif not ends["visual"]:
        add("warning", "no_visuals", "There are no visible picture clips, so the video will be black.")
    elif max(ends.values()) > ends["visual"] + 1000:
        add("warning", "black_ending", "Audio or subtitles continue after the last picture, so the video ends on black.")
    return issues


def timeline_out(timeline: ProductionTimeline, db: Session) -> dict:
    tracks = load_tracks(timeline, db)
    sources = load_sources(timeline.project_id, [clip for _, clips in tracks for clip in clips], db)
    result = []
    for track, clips in tracks:
        rows = []
        for clip in clips:
            row = {field: getattr(clip, field) for field in CLIP_FIELDS}
            row["effects"] = Effects(**(clip.effects or {})).model_dump()
            row["text_style"] = TextStyle(**(clip.text_style or {})).model_dump() if clip.kind == "text" else None
            scene, geo, asset = sources.scenes.get(clip.storyboard_scene_id), sources.geo.get(clip.geo_scene_id), sources.assets.get(clip.asset_id)
            if clip.kind == "storyboard_scene" and scene:
                row["label"] = scene.title
            elif clip.kind == "geo_scene" and geo:
                row["label"] = geo.name
            elif clip.kind == "asset" and asset:
                row["label"] = asset.name
            rows.append(row)
        result.append({"uid": track.uid, "kind": track.kind, "name": track.name, "hidden": track.hidden, "muted": track.muted, "locked": track.locked, "volume": track.volume, "role": track.role, "duck": track.duck, "clips": rows})
    return {
        "id": timeline.id, "project_id": timeline.project_id, "name": timeline.name, "revision": timeline.revision,
        "subtitle_style": SubtitleStyle(**timeline.subtitle_style).model_dump(), "export_settings": ExportSettings(**timeline.export_settings).model_dump(),
        "tracks": result, "chapters": timeline.chapters or [], "duration_ms": max((clip.start_ms + clip.duration_ms for _, clips in tracks for clip in clips), default=0),
        "issues": find_issues(tracks, sources), "defaults": timeline.defaults, "updated_at": timeline.updated_at,
    }


def asset_out(asset: MediaAsset) -> dict:
    return {
        "id": asset.id, "project_id": asset.project_id, "kind": asset.kind, "name": asset.name, "size_bytes": asset.size_bytes, "duration_ms": asset.duration_ms,
        "width": asset.width, "height": asset.height, "has_audio": asset.has_audio, "details": asset.details, "available": is_available(asset),
        "has_thumbnail": thumbnail_path(asset).exists(), "created_at": asset.created_at,
    }


def project_sources(project_id: int, db: Session) -> dict:
    """Existing storyboard scenes, narration, and maps that can be placed on a timeline."""
    geo = db.scalars(select(GeoScene).options(selectinload(GeoScene.markers), selectinload(GeoScene.routes), selectinload(GeoScene.regions)).where(GeoScene.project_id == project_id).order_by(GeoScene.id)).all()
    boards = db.scalars(
        select(Storyboard).join(ScriptDocument).where(ScriptDocument.project_id == project_id)
        .options(selectinload(Storyboard.scenes).selectinload(StoryboardScene.narration_segments)).order_by(Storyboard.id.desc()).limit(50)
    ).all()
    linked: dict[int, list[dict]] = {}
    for scene in geo:
        if scene.storyboard_scene_id:
            linked.setdefault(scene.storyboard_scene_id, []).append({"id": scene.id, "name": scene.name})
    return {
        "storyboards": [{
            "id": board.id, "title": board.title or f"Storyboard #{board.id}",
            "scenes": [{
                "id": scene.id, "scene_number": scene.scene_number, "title": scene.title, "description": scene.description, "duration_seconds": scene.duration_seconds,
                "geo_scenes": linked.get(scene.id, []),
                "narration": [{"id": item.id, "text": item.text, "estimated_duration_seconds": item.estimated_duration_seconds} for item in sorted(scene.narration_segments, key=lambda item: item.segment_number)],
            } for scene in board.scenes],
        } for board in boards],
        "geo_scenes": [{"id": scene.id, "name": scene.name, "storyboard_scene_id": scene.storyboard_scene_id, "markers": len(scene.markers), "routes": len(scene.routes), "regions": len(scene.regions), "camera_ms": camera.duration_ms(scene.camera),
                        "places": list(dict.fromkeys(marker.label for marker in scene.markers if marker.visible and marker.label.strip()))[:MAX_PLACES]} for scene in geo],
    }
