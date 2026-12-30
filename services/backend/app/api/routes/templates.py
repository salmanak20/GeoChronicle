"""Timeline templates and the projects made from them."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.health import authorize
from app.api.routes.production import MAX_TIMELINES, ProductionRoute, _owned, require_project
from app.db.session import get_session
from app.models import ProductionTimeline, Project
from app.schemas.project import ProjectResponse, ProjectStatus
from app.schemas.template import ProjectFromTemplate, TemplateFile, TemplateFromTimeline, TemplateSave
from app.services import templates, timeline as timelines
from app.services.media import MediaError

router = APIRouter(tags=["timeline templates"], dependencies=[Depends(authorize)], route_class=ProductionRoute)


@router.get("/templates")
def list_templates(db: Session = Depends(get_session)) -> list[dict]:
    return templates.listing(db)


@router.post("/templates", status_code=201)
def create_template(payload: TemplateSave, db: Session = Depends(get_session)) -> dict:
    return templates.create(payload, db)


@router.post("/templates/from-timeline", status_code=201)
def template_from_timeline(payload: TemplateFromTimeline, db: Session = Depends(get_session)) -> dict:
    timeline = _owned(ProductionTimeline, payload.timeline_id, payload.project_id, "timeline", db)
    return templates.create(templates.from_timeline(timeline, payload.name, payload.description, payload.category, db), db)


@router.post("/templates/import", status_code=201)
def import_template(payload: TemplateFile, db: Session = Depends(get_session)) -> dict:
    return templates.create(TemplateSave(**payload.model_dump(exclude={"format", "version"})), db)


@router.get("/templates/{template_id}")
def get_template(template_id: str, db: Session = Depends(get_session)) -> dict:
    return templates.detail(template_id, db)


@router.put("/templates/{template_id}")
def update_template(template_id: str, payload: TemplateSave, db: Session = Depends(get_session)) -> dict:
    return templates.change(template_id, payload, db)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: str, db: Session = Depends(get_session)) -> Response:
    templates.remove(template_id, db)
    return Response(status_code=204)


@router.post("/templates/{template_id}/duplicate", status_code=201)
def duplicate_template(template_id: str, db: Session = Depends(get_session)) -> dict:
    return templates.duplicate(template_id, db)


@router.get("/templates/{template_id}/file")
def template_file(template_id: str, db: Session = Depends(get_session)) -> dict:
    return templates.to_file(template_id, db)


@router.post("/templates/{template_id}/projects", status_code=201)
def project_from_template(template_id: str, payload: ProjectFromTemplate, db: Session = Depends(get_session)) -> dict:
    template = templates.find(template_id, db)
    look = template.document.settings
    values = payload.model_dump() | {"aspect_ratio": payload.aspect_ratio or look.aspect_ratio, "visual_style": payload.visual_style or look.visual_style}
    project = Project(**values, status=ProjectStatus.DRAFT.value)
    db.add(project)
    try:
        db.flush()
        project_id = project.id
        timeline = templates.add_timeline(project, template, db)
    except Exception:
        db.rollback()
        raise
    return {"project": ProjectResponse.model_validate(db.get(Project, project_id)).model_dump(mode="json"), "timeline_id": timeline.id}


@router.post("/projects/{project_id}/production/timelines/from-template/{template_id}", status_code=201)
def timeline_from_template(template_id: str, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    if (db.scalar(select(func.count(ProductionTimeline.id)).where(ProductionTimeline.project_id == project.id)) or 0) >= MAX_TIMELINES:
        raise MediaError("too_many_timelines", f"A project can hold at most {MAX_TIMELINES} timelines")
    try:
        return timelines.timeline_out(templates.add_timeline(project, templates.find(template_id, db), db), db)
    except Exception:
        db.rollback()
        raise
