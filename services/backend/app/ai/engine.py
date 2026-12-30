"""How a text task asks a question, whichever provider answers it."""
import asyncio
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

SHORT_TASK_SECONDS = 75  # The desktop shell waits 90 seconds for a direct answer.


@dataclass(frozen=True)
class Request:
    task: str  # One of registry.TEXT_TASKS. It decides the model.
    system: str
    prompt: str
    shape: type[BaseModel]
    links: tuple[str, ...] = ()  # Pages the model should open and read.
    thinking: str | None = None  # Overrides the usual effort for the task.


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    provider: str
    model: str
    links: dict[str, str] = field(default_factory=dict)  # Each page and what became of it: success, error, paywall, or unsafe.
    note: str | None = None


async def ask(provider: Any, request: Request, project_id: int | None = None) -> Answer:
    if hasattr(provider, "answer"):
        return await provider.answer(request, project_id)
    data = await asyncio.to_thread(provider.generate_json, system=request.system, prompt=request.prompt)
    return Answer(data, "openai_compatible", str(getattr(provider, "model", "")))


def ask_now(provider: Any, request: Request, project_id: int | None = None) -> Answer:
    """For short tasks whose answer the caller waits for. Call it from a worker thread, never from an event loop."""
    from app.services.generation.http import GenerationError

    async def limited() -> Answer:
        try:
            async with asyncio.timeout(SHORT_TASK_SECONDS):
                return await ask(provider, request, project_id)
        except TimeoutError as exc:
            raise GenerationError("timeout", "The AI provider took too long to answer. The request may still have been charged; try again, or choose a faster model in Settings.") from exc

    return asyncio.run(limited())
