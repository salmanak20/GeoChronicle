"""The AI engine: text tasks in the background, the model for each task, token counts, and maps from suggestions."""
from fastapi import APIRouter, Body, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import maps, tasks, usage
from app.api.routes.health import authorize
from app.api.routes.production import ProductionRoute, _owned, require_project
from app.db.session import get_session
from app.models import AiTask, Project, ScriptDocument, Storyboard, StoryboardScene
from app.schemas.ai import TaskRequest, TextModelUpdate
from app.services import providers
from app.services.generation import catalog
from app.services.media import MediaError

router = APIRouter(dependencies=[Depends(authorize)], route_class=ProductionRoute, tags=["AI engine"])
PROJECT = "/projects/{project_id}/ai/tasks"


@router.put("/ai/text-models")
def update_text_model(payload: TextModelUpdate, db: Session = Depends(get_session)) -> dict:
    catalog.save_text_model(payload.task, payload.model, db)
    return catalog.overview(db)


@router.get("/ai/usage")
def get_usage(db: Session = Depends(get_session)) -> dict:
    return usage.summary(db)


@router.get(PROJECT)
def list_tasks(project: Project = Depends(require_project), db: Session = Depends(get_session)) -> list[dict]:
    return [tasks.task_out(row) for row in db.scalars(select(AiTask).where(AiTask.project_id == project.id).order_by(AiTask.id.desc()).limit(50))]


@router.post(PROJECT, status_code=202)
def start_task(payload: TaskRequest = Body(), project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return tasks.task_out(tasks.start(payload.task, project, payload.model_dump(exclude={"task"}), providers.configured_ai_provider, db))


@router.get(f"{PROJECT}/{{task_id}}")
def get_task(task_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    return tasks.task_out(_owned(AiTask, task_id, project.id, "AI task", db))


@router.post(f"{PROJECT}/{{task_id}}/cancel")
def cancel_task(task_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    tasks.cancel(_owned(AiTask, task_id, project.id, "AI task", db), db)
    db.expire_all()
    return tasks.task_out(_owned(AiTask, task_id, project.id, "AI task", db))


@router.delete(f"{PROJECT}/{{task_id}}", status_code=204)
def delete_task(task_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> Response:
    """Remove a report. A script or storyboard that the task created stays."""
    row = _owned(AiTask, task_id, project.id, "AI task", db)
    if row.status == "running":
        raise MediaError("task_running", "Cancel this before removing it.", 409)
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.post("/projects/{project_id}/storyboard-scenes/{scene_id}/map", status_code=201)
def create_map(scene_id: int, project: Project = Depends(require_project), db: Session = Depends(get_session)) -> dict:
    scene = db.scalar(select(StoryboardScene).join(Storyboard).join(ScriptDocument).where(StoryboardScene.id == scene_id, ScriptDocument.project_id == project.id))
    if scene is None:
        raise MediaError("scene_not_found", "This scene was not found in the project", 404)
    return maps.create(project, scene, db)
