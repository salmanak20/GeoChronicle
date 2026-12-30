"""Which providers are switched on, whether they can be used now, and the preferred model for each kind of work."""
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import registry
from app.models import ApplicationSettings, ProviderConfiguration
from app.services import credentials
from app.services.generation.http import GenerationError
from app.services.generation.providers import KINDS, PROVIDERS, Provider
from app.services.media import MediaError

DEFAULTS_KEY = "generation_defaults"
TEXT_MODELS_KEY = "text_models"
PREFIX = "media:"


def require(provider_id: str) -> Provider:
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        raise MediaError("provider_not_found", "This AI provider is not supported.", 404)
    return provider


def _row(provider_id: str, db: Session) -> ProviderConfiguration | None:
    return db.scalar(select(ProviderConfiguration).where(ProviderConfiguration.provider_name == PREFIX + provider_id).order_by(ProviderConfiguration.id).limit(1))


def _ensure_row(provider_id: str, db: Session) -> ProviderConfiguration:
    row = _row(provider_id, db)
    if row is None:
        row = ProviderConfiguration(provider_name=PREFIX + provider_id, enabled=True, configuration={})
        db.add(row)
    return row


def is_enabled(provider_id: str, db: Session) -> bool:
    row = _row(provider_id, db)
    return row is None or row.enabled


def set_enabled(provider_id: str, enabled: bool, db: Session) -> None:
    _ensure_row(provider_id, db).enabled = enabled
    db.commit()


def forget_check(credential: str, db: Session) -> None:
    """A new or removed key makes the last check meaningless."""
    for provider in PROVIDERS.values():
        row = _row(provider.id, db) if provider.credential == credential else None
        if row is not None:
            row.configuration = {key: value for key, value in (row.configuration or {}).items() if key != "check"}
    db.commit()


async def check(provider_id: str) -> dict:
    """Ask the provider whether the saved key works. Uses only free requests."""
    provider = require(provider_id)
    key = credentials.get(provider.credential)
    if key is None:
        raise MediaError("credentials_missing", f"Add an API key for {provider.name} first.", 409)
    try:
        found = await provider.validate(key)
        details = found if isinstance(found, dict) else {"message": found}
        return {"ok": True, "code": None, **details, "checked_at": datetime.now(UTC).isoformat()}
    except GenerationError as exc:
        return {"ok": False, "code": exc.code, "message": exc.message, "checked_at": datetime.now(UTC).isoformat()}


def save_check(provider_id: str, result: dict, db: Session) -> None:
    row = _ensure_row(provider_id, db)
    row.configuration = {**(row.configuration or {}), "check": result}
    db.commit()


def provider_out(provider: Provider, db: Session) -> dict:
    row = _row(provider.id, db)
    enabled = row is None or row.enabled
    last = (row.configuration or {}).get("check") if row else None
    try:
        key_source, problem = credentials.source(provider.credential), None
    except MediaError as exc:
        key_source, problem = None, exc.message
    has_key = key_source is not None
    # Only a rejected key makes a provider unusable. A failed connection may be gone by the next try.
    rejected = bool(last and not last["ok"] and last["code"] == "invalid_credentials")
    status = "unavailable" if problem else "no_key" if not has_key else "disabled" if not enabled else "key_rejected" if rejected else "ready"
    return {**provider.out(), "credential": provider.credential, "enabled": enabled, "has_key": has_key, "key_source": key_source, "status": status, "problem": problem, "last_check": last}


def _saved(key: str, db: Session) -> dict:
    row = db.scalar(select(ApplicationSettings).where(ApplicationSettings.setting_key == key))
    return row.setting_value if row and isinstance(row.setting_value, dict) else {}


def _save(key: str, value: dict, db: Session) -> None:
    row = db.scalar(select(ApplicationSettings).where(ApplicationSettings.setting_key == key))
    if row is None:
        db.add(ApplicationSettings(setting_key=key, setting_value=value))
    else:
        row.setting_value = value
    db.commit()


def defaults(db: Session) -> dict:
    saved = _saved(DEFAULTS_KEY, db)
    result = {}
    for kind in KINDS:
        choice = saved.get(kind) or {}
        provider = PROVIDERS.get(choice.get("provider"))
        known = provider and any(model.id == choice.get("model") and model.kind == kind for model in provider.models)
        result[kind] = {"provider": provider.id, "model": choice["model"]} if known else None
    return result


def save_default(kind: str, choice: dict | None, db: Session) -> None:
    _save(DEFAULTS_KEY, {**defaults(db), kind: choice}, db)


def text_models(db: Session) -> dict[str, str]:
    """The Gemini model for each text task. A choice that is no longer offered falls back to the default."""
    saved = _saved(TEXT_MODELS_KEY, db)
    return {task.id: saved[task.id] if registry.text_model(saved.get(task.id)) else registry.DEFAULT_TEXT_MODEL for task in registry.TEXT_TASKS}


def save_text_model(task: str, model: str | None, db: Session) -> None:
    if model is not None and registry.text_model(model) is None:
        raise MediaError("unknown_model", "This text model is not supported.")
    _save(TEXT_MODELS_KEY, {**_saved(TEXT_MODELS_KEY, db), task: model}, db)


def overview(db: Session) -> dict:
    try:
        research_key, store = credentials.exists("tavily"), None
    except MediaError as exc:
        research_key, store = False, exc.message
    chosen = text_models(db)
    text = {"default": registry.DEFAULT_TEXT_MODEL, "models": [asdict(model) for model in registry.TEXT_MODELS], "tasks": [{"id": task.id, "label": task.label, "model": chosen[task.id]} for task in registry.TEXT_TASKS]}
    return {"text": text, "providers": [provider_out(provider, db) for provider in PROVIDERS.values()], "defaults": defaults(db), "credential_store": "Windows Credential Manager", "credential_store_problem": store, "research_key": research_key}
