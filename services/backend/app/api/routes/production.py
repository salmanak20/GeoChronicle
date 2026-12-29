"""Video production API. Every route is scoped to one project."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.health import authorize
from app.db.session import get_session
from app.models import GeoScene, MediaAsset, ProductionTimeline, Project, RenderJob, ScriptDocument, Storyboard, StoryboardScene, TimelineClip, TimelineTrack
from app.schemas.production import AssetImport, ExportSettings, RenderRequest, SubtitleStyle, TimelineCreate, TimelineSave
from app.services import fonts, graphics, media, render, timeline as timelines
from app.services.media import MediaError

MAX_ASSETS = 1000
MAX_TIMELINES = 20
CONTENT_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/mp4", "webm": "video/webm",
    "mkv": "video/x-matroska", "mp3": "audio/mpeg", "wav": "audio/wav", "aac": "audio/aac", "m4a": "audio/mp4", "flac": "audio/flac", "ogg": "audio/ogg", "opus": "audio/ogg",
}
NO_STORE = {"Cache-Control": "no-cache"}


class ProductionRoute(APIRoute):
    """Turn schema errors into one readable message, which is what the desktop app displays."""

    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def readable(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                first = exc.errors()[0]
                field = next((str(part).replace("_", " ") for part in reversed(first["loc"]) if isinstance(part, str) and part != "body"), "")
                message = first["msg"].removeprefix("Value error, ")
                raise MediaError("invalid_request", message if first["type"] == "value_error" or not field else f"{field.capitalize()}: {message}") from exc

        return readable


router = APIRouter(prefix="/projects/{project_id}/production", tags=["video production"], dependencies=[Depends(authorize)], route_class=ProductionRoute)


def require_project(project_id: int, db: Session = Depends(get_session)) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise MediaError("project_not_found", f"Project {project_id} was not found", 404)
    return project


def _owned(model, row_id: int, project_id: int, label: str, db: Session):
    row = db.get(model, row_id)
    if row is None or row.project_id != project_id:
        raise MediaError(f"{label.replace(' ', '_')}_not_found", f"This {label} was not found in the project", 404)
    return row


# ── FFmpeg and project content ────────────────────────────────────────────────

@router.get("/engine")
def engine(project: Project = Depends(require_project)) -> dict:
    return media.engine_status()


@router.get("/fonts")
def list_fonts(project: Project = Depends(require_project)) -> list[dict]:
    """Fonts that titles can use, with the line height the live preview needs to match FFmpeg."""
    return [{"name": name, "line_height": line_height} for name, line_height in fonts.installed().items()]


@router.get("/sources")
def sources(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return timelines.project_sources(project.id, db)


@router.get("/stills/{kind}/{scene_id}")
def still(kind: str, scene_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    """The same drawing the renderer uses for a map or storyboard scene."""
    width, height = render.output_size(project.aspect_ratio, 540)
    if kind == "geo":
        drawing = graphics.map_ass(_owned(GeoScene, scene_id, project.id, "geographic scene", db), width, height)
    elif kind == "storyboard":
        scene = db.scalar(select(StoryboardScene).join(Storyboard).join(ScriptDocument).where(ScriptDocument.project_id == project.id, StoryboardScene.id == scene_id))
        if scene is None:
            raise MediaError("storyboard_scene_not_found", "This storyboard scene was not found in the project", 404)
        geo = db.scalar(select(GeoScene).where(GeoScene.project_id == project.id, GeoScene.storyboard_scene_id == scene_id).order_by(GeoScene.id).limit(1))
        drawing = graphics.map_ass(geo, width, height) if geo else graphics.card_ass(scene, width, height)
    else:
        raise MediaError("still_not_found", "Unknown picture type", 404)
    return FileResponse(graphics.render_still(drawing, width, height), media_type="image/png", headers=NO_STORE)


# ── Assets ────────────────────────────────────────────────────────────────────

@router.get("/assets")
def list_assets(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(MediaAsset).where(MediaAsset.project_id == project.id).order_by(MediaAsset.id.desc())).all()
    return [timelines.asset_out(row) for row in rows]


@router.post("/assets", status_code=201)
def import_asset(payload: AssetImport, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    project_id = project.id
    if (db.scalar(select(func.count(MediaAsset.id)).where(MediaAsset.project_id == project_id)) or 0) >= MAX_ASSETS:
        raise MediaError("too_many_assets", f"A project can hold at most {MAX_ASSETS} media files")
    db.rollback()  # Copying can take minutes; do not hold a read transaction open meanwhile.
    asset = media.import_file(project_id, payload.path)
    try:
        if db.get(Project, project_id) is None:
            raise MediaError("project_not_found", "The project was deleted during the import", 404)
        db.add(asset)
        db.commit()
    except Exception:
        db.rollback()
        media.remove_asset_files(asset)
        raise
    db.refresh(asset)
    return timelines.asset_out(asset)


@router.delete("/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: int, force: bool = False, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> Response:
    """Remove the managed copy. The user's original file is never touched."""
    asset = _owned(MediaAsset, asset_id, project.id, "media file", db)
    if render.active_jobs(project.id, db):
        raise MediaError("render_in_progress", "Media cannot be removed while this project is rendering", 409)
    used = db.scalar(select(func.count()).select_from(TimelineClip).where(TimelineClip.asset_id == asset.id)) or 0
    if used and not force:
        raise MediaError("asset_in_use", f"“{asset.name}” is used by {used} timeline {'clip' if used == 1 else 'clips'}", 409)
    db.delete(asset)
    db.commit()
    media.remove_asset_files(asset)
    return Response(status_code=204)


@router.get("/assets/{asset_id}/content")
def asset_content(asset_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    asset = _owned(MediaAsset, asset_id, project.id, "media file", db)
    path = media.asset_path(asset)
    if not media.is_available(asset):
        raise MediaError("media_missing", f"The media file “{asset.name}” is missing", 404)
    return FileResponse(path, media_type=CONTENT_TYPES.get(path.suffix[1:], "application/octet-stream"), headers=NO_STORE)


@router.get("/assets/{asset_id}/thumbnail")
def asset_thumbnail(asset_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    path = media.thumbnail_path(_owned(MediaAsset, asset_id, project.id, "media file", db))
    if not path.is_file():
        raise MediaError("thumbnail_missing", "This media file has no thumbnail", 404)
    return FileResponse(path, media_type="image/jpeg", headers=NO_STORE)


@router.get("/assets/{asset_id}/cues")
def asset_cues(asset_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    asset = _owned(MediaAsset, asset_id, project.id, "media file", db)
    if asset.kind != "subtitle":
        raise MediaError("not_subtitles", "This media file is not a subtitle file")
    if not media.is_available(asset):
        raise MediaError("media_missing", f"The media file “{asset.name}” is missing", 404)
    cues, adjusted = media.parse_srt(media.asset_path(asset).read_bytes())
    return {"cues": cues, "adjusted": adjusted}


# ── Timelines ─────────────────────────────────────────────────────────────────

@router.get("/timelines")
def list_timelines(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(ProductionTimeline).where(ProductionTimeline.project_id == project.id).order_by(ProductionTimeline.id)).all()
    return [{"id": row.id, "name": row.name, "updated_at": row.updated_at} for row in rows]


@router.post("/timelines", status_code=201)
def create_timeline(payload: TimelineCreate, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    if (db.scalar(select(func.count(ProductionTimeline.id)).where(ProductionTimeline.project_id == project.id)) or 0) >= MAX_TIMELINES:
        raise MediaError("too_many_timelines", f"A project can hold at most {MAX_TIMELINES} timelines")
    row = ProductionTimeline(project_id=project.id, name=payload.name, subtitle_style=SubtitleStyle().model_dump(), export_settings=ExportSettings().model_dump())
    db.add(row)
    db.flush()
    for position, (uid, kind, name) in enumerate((("visual-main", "visual", "Video 1"), ("audio-main", "audio", "Audio 1"), ("subtitle-main", "subtitle", "Subtitles"))):
        db.add(TimelineTrack(timeline_id=row.id, uid=uid, kind=kind, name=name, position=position))
    db.commit()
    return timelines.timeline_out(row, db)


@router.get("/timelines/{timeline_id}")
def get_timeline(timeline_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return timelines.timeline_out(_owned(ProductionTimeline, timeline_id, project.id, "timeline", db), db)


@router.put("/timelines/{timeline_id}")
def save_timeline(timeline_id: int, payload: TimelineSave, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    project_id = project.id
    timelines.save_timeline(_owned(ProductionTimeline, timeline_id, project_id, "timeline", db), payload, db)
    return timelines.timeline_out(_owned(ProductionTimeline, timeline_id, project_id, "timeline", db), db)


@router.delete("/timelines/{timeline_id}", status_code=204)
def delete_timeline(timeline_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> Response:
    row = _owned(ProductionTimeline, timeline_id, project.id, "timeline", db)
    if any(job.timeline_id == row.id for job in render.active_jobs(project.id, db)):
        raise MediaError("render_in_progress", "This timeline is rendering. Cancel the render first.", 409)
    db.delete(row)
    db.commit()
    return Response(status_code=204)


# ── Renders ───────────────────────────────────────────────────────────────────

@router.post("/timelines/{timeline_id}/renders", status_code=202)
def start_render(timeline_id: int, payload: RenderRequest, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return render.job_out(render.start_render(_owned(ProductionTimeline, timeline_id, project.id, "timeline", db), payload, db))


@router.get("/renders")
def list_renders(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(RenderJob).where(RenderJob.project_id == project.id).order_by(RenderJob.id.desc()).limit(50)).all()
    return [render.job_out(row) for row in rows]


@router.get("/renders/{job_id}")
def get_render(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return render.job_out(_owned(RenderJob, job_id, project.id, "render", db))


@router.post("/renders/{job_id}/cancel")
def cancel_render(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    _owned(RenderJob, job_id, project.id, "render", db)
    db.rollback()
    render.manager.cancel(job_id)
    db.expire_all()
    return render.job_out(_owned(RenderJob, job_id, project.id, "render", db))


@router.delete("/renders/{job_id}", status_code=204)
def delete_render(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> Response:
    job = _owned(RenderJob, job_id, project.id, "render", db)
    if job.status in render.ACTIVE:
        raise MediaError("render_in_progress", "Cancel this render before removing it", 409)
    render.delete_job(job, db)
    return Response(status_code=204)


def _finished_file(job_id: int, project_id: int, db: Session):
    path = render.job_file(_owned(RenderJob, job_id, project_id, "render", db))
    if path is None:
        raise MediaError("render_missing", "This rendered video is no longer available", 404)
    return path


@router.get("/renders/{job_id}/content")
def render_content(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    return FileResponse(_finished_file(job_id, project.id, db), media_type="video/mp4", headers=NO_STORE)


@router.get("/renders/{job_id}/location")
def render_location(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    """Used only by the native shell to reveal or export a file; the web view never receives this path."""
    return {"path": str(_finished_file(job_id, project.id, db))}
