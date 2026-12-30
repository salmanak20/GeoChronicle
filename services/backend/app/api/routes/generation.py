"""AI providers, API keys, and generation jobs. Keys go in and are never sent back."""
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.routes.health import authorize
from app.api.routes.production import CONTENT_TYPES, NO_STORE, ProductionRoute, _owned, require_project
from app.db.session import get_session
from app.models import GeneratedFile, GenerationJob, NarrationSegment, Project, ScriptDocument, Storyboard, StoryboardScene
from app.schemas.generation import CredentialUpdate, DefaultUpdate, GenerationRequest, ProviderUpdate
from app.services import credentials, timeline as timelines
from app.services.generation import catalog, jobs
from app.services.generation.http import GenerationError
from app.services.generation.providers import find_model
from app.services.media import MediaError

router = APIRouter(dependencies=[Depends(authorize)], route_class=ProductionRoute, tags=["AI generation"])
CredentialName = Literal[credentials.NAMES]


# ── Providers ─────────────────────────────────────────────────────────────────

@router.get("/ai/providers")
def list_providers(db: Session = Depends(get_session)) -> dict:
    return catalog.overview(db)


@router.patch("/ai/providers/{provider_id}")
def update_provider(provider_id: str, payload: ProviderUpdate, db: Session = Depends(get_session)) -> dict:
    catalog.set_enabled(catalog.require(provider_id).id, payload.enabled, db)
    return catalog.overview(db)


@router.post("/ai/providers/{provider_id}/check")
async def check_provider(provider_id: str, db: Session = Depends(get_session)) -> dict:
    catalog.save_check(provider_id, await catalog.check(provider_id), db)
    return catalog.overview(db)


@router.get("/ai/providers/{provider_id}/voices")
async def list_voices(provider_id: str) -> list[dict]:
    provider = catalog.require(provider_id)
    key = credentials.get(provider.credential)
    if key is None:
        raise MediaError("credentials_missing", f"Add an API key for {provider.name} in Settings first.", 409)
    try:
        return await provider.voices(key)
    except GenerationError as exc:
        raise MediaError(exc.code, exc.message, 502) from exc


@router.put("/ai/defaults")
def update_default(payload: DefaultUpdate, db: Session = Depends(get_session)) -> dict:
    if payload.choice:
        try:
            find_model(payload.choice.provider, payload.choice.model, payload.kind)
        except GenerationError as exc:
            raise MediaError(exc.code, exc.message) from exc
    catalog.save_default(payload.kind, payload.choice.model_dump() if payload.choice else None, db)
    return catalog.overview(db)


@router.put("/ai/credentials/{name}", status_code=204)
def save_credential(name: CredentialName, payload: CredentialUpdate, db: Session = Depends(get_session)) -> Response:
    credentials.store(name, payload.key.get_secret_value())
    catalog.forget_check(name, db)
    return Response(status_code=204)


@router.delete("/ai/credentials/{name}", status_code=204)
def delete_credential(name: CredentialName, db: Session = Depends(get_session)) -> Response:
    credentials.delete(name)
    catalog.forget_check(name, db)
    return Response(status_code=204)


# ── Jobs ──────────────────────────────────────────────────────────────────────

PROJECT = "/projects/{project_id}/generation"


@router.get(f"{PROJECT}/jobs")
def list_jobs(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> list[dict]:
    rows = db.scalars(select(GenerationJob).where(GenerationJob.project_id == project.id).order_by(GenerationJob.id.desc()).limit(200).options(selectinload(GenerationJob.files))).all()
    return [jobs.job_out(row) for row in rows]


@router.post(f"{PROJECT}/jobs", status_code=202)
def create_job(payload: GenerationRequest, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    values = payload.model_dump(exclude={"kind", "provider", "model"})
    if payload.narration_segment_id is not None:
        owner = db.scalar(select(ScriptDocument.project_id).join(Storyboard).join(StoryboardScene).join(NarrationSegment).where(NarrationSegment.id == payload.narration_segment_id))
        if owner != project.id:
            raise MediaError("narration_not_found", "This narration was not found in the project", 404)
    return jobs.job_out(jobs.create(project, payload.kind, payload.provider, payload.model, values, db))


@router.get(f"{PROJECT}/jobs/{{job_id}}")
def get_job(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return jobs.job_out(_owned(GenerationJob, job_id, project.id, "generation", db))


@router.post(f"{PROJECT}/jobs/{{job_id}}/cancel")
def cancel_job(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    _owned(GenerationJob, job_id, project.id, "generation", db)
    db.rollback()
    jobs.manager.cancel(job_id)
    db.expire_all()
    return jobs.job_out(_owned(GenerationJob, job_id, project.id, "generation", db))


@router.post(f"{PROJECT}/jobs/{{job_id}}/retry", status_code=202)
def retry_job(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return jobs.job_out(jobs.retry(project, _owned(GenerationJob, job_id, project.id, "generation", db), db))


@router.delete(f"{PROJECT}/jobs/{{job_id}}", status_code=204)
def delete_job(job_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> Response:
    """Remove a generation from the history. Results that were imported stay in the media library."""
    jobs.delete(_owned(GenerationJob, job_id, project.id, "generation", db), db)
    return Response(status_code=204)


@router.post(f"{PROJECT}/files/{{file_id}}/import", status_code=201)
def import_file(file_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return timelines.asset_out(jobs.import_result(_owned(GeneratedFile, file_id, project.id, "generated file", db), db))


@router.get(f"{PROJECT}/files/{{file_id}}/content")
def file_content(file_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    path = jobs.file_path(_owned(GeneratedFile, file_id, project.id, "generated file", db))
    if not path.is_file():
        raise MediaError("media_missing", "This generated file is missing", 404)
    return FileResponse(path, media_type=CONTENT_TYPES.get(path.suffix[1:], "application/octet-stream"), headers=NO_STORE)


@router.get(f"{PROJECT}/files/{{file_id}}/thumbnail")
def file_thumbnail(file_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> FileResponse:
    path = jobs.file_thumbnail(_owned(GeneratedFile, file_id, project.id, "generated file", db))
    if not path.is_file():
        raise MediaError("thumbnail_missing", "This generated file has no thumbnail", 404)
    return FileResponse(path, media_type="image/jpeg", headers=NO_STORE)


@router.get(f"{PROJECT}/files/{{file_id}}/location")
def file_location(file_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    """Used only by the native shell to save a copy; the web view never receives this path."""
    path = jobs.file_path(_owned(GeneratedFile, file_id, project.id, "generated file", db))
    if not path.is_file():
        raise MediaError("media_missing", "This generated file is missing", 404)
    return {"path": str(path)}
