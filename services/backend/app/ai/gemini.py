"""The only code that talks to Google Gemini. Text tasks and the media adapter both use it.

Requests follow https://aistudio.google.com/docs/interactions-overview. The key is read from Windows
Credential Manager for each request and sent only in a header to Google's own host.
"""
import asyncio
import logging
import random
from typing import Any

from pydantic import ValidationError

from app.ai import registry, usage
from app.ai.answers import schema
from app.ai.engine import Answer, Request
from app.services import credentials
from app.services.generation import http
from app.services.generation.http import GenerationError
from app.services.media import MediaError

logger = logging.getLogger("geochronicle.ai")

NAME, CREDENTIAL = "Google Gemini", "google"
HOST = "generativelanguage.googleapis.com"
BASE = f"https://{HOST}/v1beta"
MAX_ATTEMPTS = 4
MAX_WAIT_SECONDS = 20  # A longer wait is reported instead, so the user can decide.
TEXT_TIMEOUT = 600
_ACCOUNT_CODES = ("insufficient_credits", "account_setup_needed", "not_permitted")


def headers(key: str) -> dict[str, str]:
    return {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}


async def interact(key: str, body: dict[str, Any], *, purpose: str, project_id: int | None = None, timeout: float = 900, retry_errors: bool = False) -> dict:
    """Send one request and return its finished answer.

    It is repeated, with growing pauses, only if Google said that it did not start, or if it was never sent.
    `retry_errors` adds Google's internal errors. Media requests leave it off, because repeating one of those could cost twice.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            data = await http.request_json(NAME, key, "POST", f"{BASE}/interactions", headers=headers(key), timeout=timeout, json=body)
            break
        except GenerationError as exc:
            if exc.code in _ACCOUNT_CODES and registry.paid_only(body["model"]):
                raise GenerationError(exc.code, f"{exc.message} {registry.label(body['model'])} also needs a Gemini account with billing turned on.") from exc
            wait = exc.retry_after if exc.retry_after is not None else http.BACKOFF_SECONDS * 2 ** (attempt - 1) * random.uniform(0.8, 1.2)
            if attempt == MAX_ATTEMPTS or wait > MAX_WAIT_SECONDS or not (exc.not_started or retry_errors and exc.code == "provider_unavailable"):
                raise
            logger.info("%s asked for a pause (%s), attempt %s", NAME, exc.code, attempt)
            await asyncio.sleep(wait)
    await asyncio.to_thread(usage.record, purpose, body["model"], project_id, data.get("usage"))
    status = data.get("status", "completed")
    if status == "incomplete":
        raise GenerationError("answer_incomplete", f"{NAME} stopped before its answer was complete, so it was not used. Ask for less at once, then try again.")
    if status != "completed":
        raise GenerationError("generation_failed", f"{NAME} could not finish this request. Try again or change the wording.")
    return data


def output(data: dict, kind: str) -> list[dict]:
    """The answer's blocks of one kind, from the last step that has any."""
    for step in reversed(data.get("steps") or []):
        if isinstance(step, dict) and step.get("type") == "model_output":
            blocks = [block for block in step.get("content") or [] if isinstance(block, dict) and block.get("type") == kind]
            if blocks:
                return blocks
    raise GenerationError("no_result", f"{NAME} returned no {kind}. It may have declined the prompt; change the wording and try again.")


def _links(data: dict) -> dict[str, str]:
    """What became of each page the model was asked to open."""
    result = {}
    for step in data.get("steps") or []:
        if isinstance(step, dict) and step.get("type") == "url_context_result":
            for row in step.get("result") or []:
                if isinstance(row, dict) and isinstance(row.get("url"), str):
                    result[row["url"]] = str(row.get("status") or "error").lower()
    return result


async def check(key: str) -> dict:
    """Whether Google accepts the key, and which of our models it lists. Costs nothing."""
    data = await http.request_json(NAME, key, "GET", f"{BASE}/models?pageSize=1000", headers=headers(key), timeout=20)
    listed = {str(row.get("name", "")).removeprefix("models/") for row in data.get("models") or [] if isinstance(row, dict)}
    ours = [model.id for model in (*registry.TEXT_MODELS, *registry.GEMINI_MEDIA)]
    available = [model for model in ours if model in listed]
    message = f"{len(available)} of {len(ours)} models are available. This check is free, so it cannot show whether billing is turned on" if listed else None
    return {"message": message, "models": available if listed else None}


class GeminiText:
    """Answers text tasks in a fixed structure."""

    id = "gemini"

    async def answer(self, request: Request, project_id: int | None = None) -> Answer:
        key, chosen = await asyncio.to_thread(self.ready, request.task)
        models = registry.BY_PRICE[registry.BY_PRICE.index(chosen):]
        for number, model in enumerate(models):
            try:
                data = await interact(key, self._body(model, request), purpose=request.task, project_id=project_id, timeout=TEXT_TIMEOUT, retry_errors=True)
                break
            except GenerationError as exc:
                if exc.code != "not_found" or number == len(models) - 1:
                    raise
                logger.warning("%s does not offer %s", NAME, model)
        try:
            result = request.shape.model_validate_json("".join(str(block.get("text", "")) for block in output(data, "text")))
        except ValidationError as exc:
            # The details could contain the answer itself, so they are not logged or shown.
            raise GenerationError("invalid_response", f"{NAME} returned an answer in an unexpected form. Try again.") from exc
        note = None if model == chosen else f"{registry.label(chosen)} was not available, so {registry.label(model)} was used."
        return Answer(result.model_dump(), self.id, model, _links(data), note)

    @staticmethod
    def _body(model: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model, "system_instruction": request.system, "input": request.prompt, "store": False,
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema(request.shape)},
            "generation_config": {"thinking_level": request.thinking or registry.THINKING[request.task]},
        }
        if request.links:
            body["tools"] = [{"type": "url_context"}]
        return body

    @staticmethod
    def ready(task: str) -> tuple[str, str]:
        """The key and the chosen model, or the reason why Gemini cannot be used."""
        from app.db import session as db_session
        from app.services.generation import catalog

        with db_session.SessionLocal() as db:
            if not catalog.is_enabled("google", db):
                raise GenerationError("provider_disabled", f"{NAME} is switched off in Settings.")
            model = catalog.text_models(db)[task]
        try:
            key = credentials.get(CREDENTIAL)
        except MediaError as exc:
            raise GenerationError(exc.code, exc.message) from exc
        if key is None:
            raise GenerationError("credentials_missing", f"Add your {NAME} API key in Settings first.")
        return key, model
