"""Requests for the AI engine."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.ai.registry import TEXT_TASKS
from app.schemas.production import Strict

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class TextModelUpdate(Strict):
    task: Literal[tuple(task.id for task in TEXT_TASKS)]
    model: str | None = Field(max_length=120)


class ScriptTask(Strict):
    task: Literal["script"]
    research_session_id: int | None = Field(default=None, gt=0)
    audience: Text = "general audience"
    narrative_structure: Text = "documentary"


class ScenesTask(Strict):
    task: Literal["scenes"]
    script_id: int = Field(gt=0)


class AnalysisTask(Strict):
    task: Literal["analysis"]
    research_session_id: int = Field(gt=0)
    focus: Text = ""


class VerificationTask(Strict):
    task: Literal["fact_check"]
    script_id: int = Field(gt=0)


TaskRequest = Annotated[ScriptTask | ScenesTask | AnalysisTask | VerificationTask, Field(discriminator="task")]
