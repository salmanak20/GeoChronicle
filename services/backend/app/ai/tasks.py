"""Text tasks: what each one sends, and what is kept of the answer.

`prepare` collects the material and refuses requests that cannot work. `apply` checks every reference in the
answer and adds rows without committing, so that an answer is saved completely or not at all.
"""
import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NamedTuple

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.ai import maps, prompts, registry
from app.ai.answers import AnalysisAnswer, VerificationAnswer
from app.ai.engine import Answer, Request, ask, ask_now
from app.db import session as db_session
from app.models import AiTask, Claim, ClaimSource, Project, ResearchSession, ResearchSource, ScriptDocument, ScriptSection, Storyboard, StoryboardScene
from app.services.content import clean_script_sections, snapshot
from app.services.generation.http import GenerationError
from app.services.generation.jobs import manager
from app.services.media import MediaError
from app.services.providers import ProviderUnavailable

logger = logging.getLogger("geochronicle.ai")
MAX_ROWS = 100  # Claims and sources sent with one request.


# ── Material ──────────────────────────────────────────────────────────────────

def _research(research_id: int | None, project: Project, db: Session) -> ResearchSession | None:
    row = db.get(ResearchSession, research_id) if research_id else None
    if research_id and (row is None or row.project_id != project.id):
        raise MediaError("research_session_not_found", "Research session was not found", 404)
    return row


def _script(script_id: int, project: Project, db: Session) -> ScriptDocument:
    row = db.scalar(select(ScriptDocument).where(ScriptDocument.id == script_id, ScriptDocument.project_id == project.id).options(selectinload(ScriptDocument.sections)))
    if row is None:
        raise MediaError("script_not_found", "Script was not found", 404)
    return row


def _claims(research_id: int | None, db: Session) -> list[Claim]:
    if not research_id:
        return []
    return list(db.scalars(select(Claim).where(Claim.session_id == research_id).options(selectinload(Claim.source_links).selectinload(ClaimSource.source)).order_by(Claim.id).limit(MAX_ROWS)))


def _sources(research_id: int | None, db: Session) -> list[ResearchSource]:
    return list(db.scalars(select(ResearchSource).where(ResearchSource.session_id == research_id).order_by(ResearchSource.id).limit(MAX_ROWS))) if research_id else []


def _claim_row(claim: Claim) -> dict[str, Any]:
    row = {"id": claim.id, "text": claim.text, "category": claim.category, "review_status": claim.verification_status, "sources": [link.source.url for link in claim.source_links], "source_ids": [link.source_id for link in claim.source_links]}
    return {**row, "doubt": claim.uncertainty} if claim.uncertainty else row


def _texts(script: ScriptDocument) -> list[dict[str, Any]]:
    return [{"key": row.section_key, "title": row.title, "content": row.content} for row in sorted(script.sections, key=lambda item: item.position)]


def _known(value: Any, allowed: set[int], limit: int = 50) -> list[int]:
    return list(dict.fromkeys(item for item in value if type(item) is int and item in allowed))[:limit] if isinstance(value, list) else []


def _words(value: Any, limit: int = 20) -> list[str]:
    return [str(item)[:1000] for item in value[:limit] if isinstance(item, (str, int, float))] if isinstance(value, list) else []


# ── Tasks ─────────────────────────────────────────────────────────────────────

def prepare_script(project: Project, inputs: dict[str, Any], db: Session) -> Request:
    research = _research(inputs.get("research_session_id"), project, db)
    results = research.results if research else {}
    brief = {
        "Project topic": project.topic or (research.topic if research else ""), "Duration seconds": project.target_duration_seconds, "Language": project.language, "Visual style": project.visual_style,
        "Aspect ratio": project.aspect_ratio, "Audience": inputs.get("audience") or "general audience", "Narrative structure": inputs.get("narrative_structure") or "documentary",
    }
    return prompts.script(brief, results.get("overview", ""), results.get("events", []), [_claim_row(claim) for claim in _claims(research.id if research else None, db)])


def apply_script(project: Project, inputs: dict[str, Any], answer: Answer, db: Session) -> dict[str, Any]:
    sections = clean_script_sections(answer.data)
    if not any(section["content"].strip() for section in sections):
        raise MediaError("invalid_provider_response", "The AI provider returned an empty script.", 502)
    script = ScriptDocument(project_id=project.id, research_session_id=inputs.get("research_session_id"), title=f"{project.name} script")
    script.sections = [ScriptSection(**section) for section in sections]
    db.add(script)
    db.flush()
    snapshot(db, script, "Generated script")
    return {"script_id": script.id}


def prepare_scenes(project: Project, inputs: dict[str, Any], db: Session) -> Request:
    script = _script(inputs["script_id"], project, db)
    if not any(section.content.strip() for section in script.sections):
        raise MediaError("script_empty", "Write or generate the script first.", 409)
    brief = {"Project": project.name, "Language": project.language, "Aspect ratio": project.aspect_ratio, "Visual style": project.visual_style, "Duration seconds": project.target_duration_seconds}
    claims = [{"id": claim.id, "text": claim.text, "status": claim.verification_status} for claim in _claims(script.research_session_id, db)]
    return prompts.scenes(brief, _texts(script), claims, [{"id": row.id, "title": row.title, "url": row.url} for row in _sources(script.research_session_id, db)])


def apply_scenes(project: Project, inputs: dict[str, Any], answer: Answer, db: Session) -> dict[str, Any]:
    script, raw_scenes = _script(inputs["script_id"], project, db), answer.data.get("scenes")
    if not isinstance(raw_scenes, list) or not 1 <= len(raw_scenes) <= 100:
        raise MediaError("invalid_storyboard", "The AI provider returned an invalid storyboard.", 502)
    claims, sources, sections = {row.id for row in _claims(script.research_session_id, db)}, {row.id for row in _sources(script.research_session_id, db)}, {row.section_key for row in script.sections}
    board = Storyboard(script_id=script.id, schema_version="1.1")
    for number, raw in enumerate(raw_scenes, start=1):
        if not isinstance(raw, dict) or not isinstance(raw.get("title"), str) or not raw["title"].strip():
            raise MediaError("invalid_storyboard", "A storyboard scene is missing its title.", 502)
        duration = raw.get("duration_seconds")
        board.scenes.append(StoryboardScene(
            scene_number=number, title=raw["title"].strip()[:200], script_section_key=raw.get("script_section_key") if raw.get("script_section_key") in sections else None, narration_text=str(raw.get("narration_text") or "")[:12000],
            description=str(raw.get("description") or "")[:8000], duration_seconds=duration if type(duration) is int and 1 <= duration <= 600 else 20, visual_direction=str(raw.get("visual_direction") or "")[:8000],
            historical_events=_words(raw.get("historical_events")), geographic_references=_words(raw.get("geographic_references")), claim_ids=_known(raw.get("claim_ids"), claims), source_ids=_known(raw.get("source_ids"), sources),
            transition_suggestion=str(raw.get("transition_suggestion") or "")[:300] or None, map_plan=maps.plan(raw),
        ))
    db.add(board)
    db.flush()
    return {"storyboard_id": board.id, "script_id": script.id}


def prepare_analysis(project: Project, inputs: dict[str, Any], db: Session) -> Request:
    research = _research(inputs["research_session_id"], project, db)
    if research.status != "completed":
        raise MediaError("research_not_ready", "Finish the research first.", 409)
    results = research.results
    return prompts.analysis(research.topic, inputs.get("focus") or "", results.get("overview", ""), results.get("events", []), [_claim_row(claim) for claim in _claims(research.id, db)])


def _checked(shape: type[BaseModel], answer: Answer) -> dict[str, Any]:
    try:
        return shape.model_validate(answer.data).model_dump()
    except ValidationError as exc:
        raise MediaError("invalid_provider_response", "The AI provider returned an answer in an unexpected form. Try again.", 502) from exc


def apply_analysis(project: Project, inputs: dict[str, Any], answer: Answer, db: Session) -> dict[str, Any]:
    report, claims = _checked(AnalysisAnswer, answer), {row.id for row in _claims(inputs["research_session_id"], db)}
    for row in (*report["developments"], *report["relationships"]):
        row["claim_ids"] = _known(row["claim_ids"], claims)
        if not row["claim_ids"]:
            row["basis"] = "interpretation"  # A fact needs a claim behind it.
    return report


def prepare_verification(project: Project, inputs: dict[str, Any], db: Session) -> Request:
    script = _script(inputs["script_id"], project, db)
    if not any(section.content.strip() for section in script.sections):
        raise MediaError("script_empty", "Write or generate the script first.", 409)
    return prompts.verification(_texts(script), [_claim_row(claim) for claim in _claims(script.research_session_id, db)], [{"id": row.id, "title": row.title, "url": row.url} for row in _sources(script.research_session_id, db)])


def apply_verification(project: Project, inputs: dict[str, Any], answer: Answer, db: Session) -> dict[str, Any]:
    report, script = _checked(VerificationAnswer, answer), _script(inputs["script_id"], project, db)
    sourced = {claim.id: [link.source_id for link in claim.source_links] for claim in _claims(script.research_session_id, db)}
    sources = {row.id for row in _sources(script.research_session_id, db)}
    texts = {row["key"]: " ".join(row["content"].split()) for row in _texts(script)}
    for finding in report["findings"]:
        finding["claim_ids"], finding["source_ids"] = _known(finding["claim_ids"], set(sourced)), _known(finding["source_ids"], sources)
        if finding["verdict"] == "supported" and not any(sourced[claim] for claim in finding["claim_ids"]):
            finding["verdict"], finding["explanation"] = "unsupported", f"{finding['explanation']} (The AI called this supported, but named no claim that has a source.)"
        quote = " ".join(finding["quote"].split())
        finding["section_key"] = next((key for key, text in texts.items() if quote and quote in text), None)
    return report


class Handler(NamedTuple):
    prepare: Callable[[Project, dict[str, Any], Session], Request]
    apply: Callable[[Project, dict[str, Any], Answer, Session], dict[str, Any]]


HANDLERS = {
    "script": Handler(prepare_script, apply_script), "scenes": Handler(prepare_scenes, apply_scenes),
    "analysis": Handler(prepare_analysis, apply_analysis), "fact_check": Handler(prepare_verification, apply_verification),
}


# ── Running them ──────────────────────────────────────────────────────────────

def answer_now(provider: Callable[[], Any], request: Request, project_id: int) -> Answer:
    """For a short answer that the user waits for."""
    try:
        return ask_now(provider(), request, project_id)
    except ProviderUnavailable as exc:
        raise MediaError("provider_unavailable", str(exc), 503) from exc
    except GenerationError as exc:
        raise MediaError(exc.code, exc.message, 503) from exc


def run_now(name: str, project: Project, inputs: dict[str, Any], provider: Callable[[], Any], db: Session) -> dict[str, Any]:
    handler = HANDLERS[name]
    result = handler.apply(project, inputs, answer_now(provider, handler.prepare(project, inputs, db), project.id), db)
    db.commit()
    return result


def start(name: str, project: Project, inputs: dict[str, Any], provider: Callable[[], Any], db: Session) -> AiTask:
    try:
        engine = provider()
        if hasattr(engine, "ready"):
            engine.ready(name)
    except ProviderUnavailable as exc:
        raise MediaError("provider_unavailable", str(exc), 409) from exc
    except GenerationError as exc:
        raise MediaError(exc.code, exc.message, 409) from exc
    HANDLERS[name].prepare(project, inputs, db)  # Refuses now what could not work later.
    if db.scalar(select(func.count(AiTask.id)).where(AiTask.project_id == project.id, AiTask.task == name, AiTask.status == "running")):
        raise MediaError("task_running", "This is already being generated for this project.", 409)
    row = AiTask(project_id=project.id, task=name, inputs=inputs)
    db.add(row)
    db.commit()
    db.refresh(row)
    manager.start(("task", row.id), lambda: _run(row.id, name, project.id, inputs, engine))
    return row


def cancel(row: AiTask, db: Session) -> None:
    if _settle(row.id, db, status="cancelled", message="You cancelled this. The provider may still charge for what it had done."):
        db.commit()
        manager.halt(("task", row.id))


def recover(db: Session) -> None:
    db.execute(update(AiTask).where(AiTask.status == "running").values(status="failed", error_code="interrupted", message="GeoChronicle closed before this finished. The provider may still have charged for it.", finished_at=datetime.now(UTC)))
    db.commit()


def _settle(task_id: int, db: Session, **values) -> bool:
    return bool(db.execute(update(AiTask).where(AiTask.id == task_id, AiTask.status == "running").values(finished_at=datetime.now(UTC), **values)).rowcount)


def _prepare(name: str, project_id: int, inputs: dict[str, Any]) -> Request | None:
    with db_session.SessionLocal() as db:
        project = db.get(Project, project_id)
        return HANDLERS[name].prepare(project, inputs, db) if project else None


def _finish(task_id: int, name: str, project_id: int, inputs: dict[str, Any], answer: Answer) -> None:
    """Complete the task and save its result in one step. A task that was cancelled meanwhile saves nothing."""
    with db_session.SessionLocal() as db:
        if _settle(task_id, db, status="completed", model=answer.model, message=answer.note):
            result = HANDLERS[name].apply(db.get(Project, project_id), inputs, answer, db)
            db.execute(update(AiTask).where(AiTask.id == task_id).values(result=result))
            db.commit()


def _fail(task_id: int, code: str, message: str) -> None:
    with db_session.SessionLocal() as db:
        _settle(task_id, db, status="failed", error_code=code, message=message[:500])
        db.commit()


async def _run(task_id: int, name: str, project_id: int, inputs: dict[str, Any], engine: Any) -> None:
    try:
        async with manager.text_slots:
            request = await asyncio.to_thread(_prepare, name, project_id, inputs)
            if request:
                answer = await ask(engine, request, project_id)
                await asyncio.to_thread(_finish, task_id, name, project_id, inputs, answer)
    except (GenerationError, MediaError) as exc:
        await asyncio.to_thread(_fail, task_id, exc.code, exc.message)
    except ProviderUnavailable as exc:
        await asyncio.to_thread(_fail, task_id, "provider_unavailable", str(exc))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.error("AI task %s stopped unexpectedly: %s", task_id, type(exc).__name__)
        await asyncio.to_thread(_fail, task_id, "internal_error", "This stopped because of an unexpected problem.")


def task_out(row: AiTask) -> dict[str, Any]:
    def utc(value: datetime | None) -> datetime | None:
        return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value

    return {"id": row.id, "project_id": row.project_id, "task": row.task, "status": row.status, "model": row.model, "model_name": registry.label(row.model) if row.model else None, "inputs": row.inputs, "result": row.result,
            "error_code": row.error_code, "message": row.message, "created_at": utc(row.created_at), "finished_at": utc(row.finished_at)}
