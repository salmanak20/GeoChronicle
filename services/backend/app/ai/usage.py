"""How many tokens Gemini reported. Only numbers are kept, never a prompt, an answer, or a price."""
import logging
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai import registry
from app.db import session as db_session
from app.models import AiUsage, Project

logger = logging.getLogger("geochronicle.ai")


def record(purpose: str, model: str, project_id: int | None, reported: object) -> None:
    """Counting must never make a finished answer fail."""
    fields = reported if isinstance(reported, dict) else {}

    def number(name: str) -> int:
        value = fields.get(name)
        return value if isinstance(value, int) and value >= 0 else 0

    try:
        with db_session.SessionLocal() as db:
            known = project_id if project_id is not None and db.get(Project, project_id) else None
            db.add(AiUsage(project_id=known, provider="google", model=model, purpose=purpose, total_tokens=number("total_tokens"),
                           input_tokens=number("total_input_tokens") + number("total_tool_use_tokens"), output_tokens=number("total_output_tokens") + number("total_thought_tokens")))
            db.commit()
    except SQLAlchemyError as exc:
        logger.warning("AI usage could not be recorded: %s", type(exc).__name__)


def summary(db: Session, now: datetime | None = None) -> dict:
    """This calendar month, by model."""
    start = (now or datetime.now(UTC)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = db.execute(
        select(AiUsage.model, func.count(), func.sum(AiUsage.input_tokens), func.sum(AiUsage.output_tokens)).where(AiUsage.created_at >= start).group_by(AiUsage.model).order_by(func.sum(AiUsage.total_tokens).desc())
    ).all()
    return {"since": start.date().isoformat(), "models": [{"model": model, "label": registry.label(model), "requests": count, "input_tokens": given, "output_tokens": made} for model, count, given, made in rows]}
