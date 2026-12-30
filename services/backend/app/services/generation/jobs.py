"""Generation jobs: one background event loop, durable status, and validated files.

A request is sent to a provider once. Nothing that could be billed twice is repeated without the user asking.
Text tasks (`app.ai`) run on the same loop through `start` and `halt`, and keep their own records.
"""
import asyncio
import logging
import shutil
import threading
import uuid
from collections.abc import Awaitable, Callable, Hashable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import session as db_session
from app.models import GeneratedFile, GenerationJob, MediaAsset, Project
from app.services import credentials, media
from app.services.generation import catalog
from app.services.generation.http import GenerationError
from app.services.generation.providers import PROVIDERS, Model, Task, find_model
from app.services.media import MediaError

logger = logging.getLogger("geochronicle.generation")

ACTIVE = ("queued", "running")
MAX_ACTIVE = 5
MAX_CONCURRENT = 3
MAX_CONCURRENT_TEXT = 2  # Counted apart, so that a long video never holds up a script.
MAX_JOBS = 500
MEDIA_KIND = {"image": "image", "video": "video", "speech": "audio"}
ROOM = {"image": 200 * 1024**2, "video": 500 * 1024**2, "speech": 100 * 1024**2}
# After these the provider may still hold a finished result, so a retry collects it instead of paying again.
COLLECTABLE = {"timeout", "download_failed", "provider_unreachable", "provider_unavailable", "rate_limited", "interrupted", "response_too_large", "disk_full"}


def folder_for(project_id: int) -> Path:
    return media.project_dir(project_id) / "generated"


def file_path(file: GeneratedFile) -> Path:
    return folder_for(file.project_id) / file.storage_name


def file_thumbnail(file: GeneratedFile) -> Path:
    return folder_for(file.project_id) / "thumbnails" / f"{Path(file.storage_name).stem}.jpg"


def _work_folder(project_id: int, job_id: int) -> Path:
    return folder_for(project_id) / f"work-{job_id}"


def _set_if_active(job_id: int, db: Session, **values) -> bool:
    """Change a job only while it is unfinished, so a cancelled job can never turn into a completed one."""
    changed = db.execute(update(GenerationJob).where(GenerationJob.id == job_id, GenerationJob.status.in_(ACTIVE)).values(**values)).rowcount
    db.commit()
    return bool(changed)


def _update(job_id: int, **values) -> bool:
    with db_session.SessionLocal() as db:
        return _set_if_active(job_id, db, **values)


def _fail(job_id: int, code: str, message: str) -> None:
    _update(job_id, status="failed", stage="Failed", progress=None, error_code=code, error=message[:500], finished_at=datetime.now(UTC))


def _begin(job_id: int) -> dict | None:
    if not _update(job_id, status="running", stage="Starting"):
        return None
    with db_session.SessionLocal() as db:
        job = db.get(GenerationJob, job_id)
        picture = None
        if job.request.get("image_asset_id"):
            asset = db.get(MediaAsset, job.request["image_asset_id"])
            if asset is None or asset.project_id != job.project_id or not media.is_available(asset):
                raise GenerationError("picture_missing", "The start picture is no longer in the project's media.")
            picture = media.asset_path(asset)
        provider, model = find_model(job.provider, job.model, job.kind)
        try:
            key = credentials.get(provider.credential)
            media.require_free_space(folder_for(job.project_id), ROOM[job.kind])
        except MediaError as exc:
            raise GenerationError(exc.code, exc.message) from exc
        if key is None:
            raise GenerationError("credentials_missing", f"Add an API key for {provider.name} in Settings, then try again.")
        work = _work_folder(job.project_id, job.id)
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        return {"provider": provider, "model": model, "key": key, "request": job.request, "project_id": job.project_id, "kind": job.kind, "remote_id": job.remote_id, "work": work, "picture": picture}


def _finish(job_id: int, project_id: int, kind: str, results: list[Path], note: str | None) -> None:
    """Check every result, move it into the project, and complete the job in one step."""
    folder, wanted = folder_for(project_id), MEDIA_KIND[kind]
    stored: list[GeneratedFile] = []
    kept = False
    try:
        for path in results:
            info = media.describe(path, wanted)
            if info["kind"] != wanted:
                raise MediaError("unreadable_media", f"The provider returned {info['kind']} instead of {wanted}.")
            name = f"{uuid.uuid4().hex}{path.suffix}"
            file = GeneratedFile(job_id=job_id, project_id=project_id, storage_name=name, size_bytes=path.stat().st_size, kind=wanted, duration_ms=info["duration_ms"], width=info["width"], height=info["height"], has_audio=info["has_audio"])
            stored.append(file)
            media.make_thumbnail(path, file_thumbnail(file), info)
            path.replace(folder / name)
        with db_session.SessionLocal() as db:
            values = {"status": "completed", "stage": "Completed", "progress": 100.0, "error": note[:500] if note else None, "error_code": "partial_result" if note else None, "finished_at": datetime.now(UTC)}
            if db.execute(update(GenerationJob).where(GenerationJob.id == job_id, GenerationJob.status.in_(ACTIVE)).values(**values)).rowcount:
                db.add_all(stored)
                db.commit()
                kept = True
    except MediaError as exc:
        raise GenerationError("invalid_media", f"The provider returned a file that could not be used. {exc.message}") from exc
    except OSError as exc:
        raise GenerationError("disk_full", "The result could not be saved. Check the free space on the media drive.") from exc
    finally:
        if not kept:
            for file in stored:
                remove_files(file)


def remove_files(file: GeneratedFile) -> None:
    for path in (file_path(file), file_thumbnail(file)):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("A generated file of job %s could not be removed yet", file.job_id)


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._slots: asyncio.Semaphore | None = None
        self.text_slots: asyncio.Semaphore | None = None
        self._tasks: dict[Hashable, asyncio.Task] = {}
        self._side: set[asyncio.Task] = set()

    def _running_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is None:
                self._loop = asyncio.new_event_loop()
                self._slots, self.text_slots = asyncio.Semaphore(MAX_CONCURRENT), asyncio.Semaphore(MAX_CONCURRENT_TEXT)
                self._tasks, self._side = {}, set()
                self._thread = threading.Thread(target=self._loop.run_forever, name="geochronicle-generation", daemon=True)
                self._thread.start()
            return self._loop

    def submit(self, job_id: int) -> None:
        self.start(job_id, lambda: self._run(job_id))

    def start(self, key: Hashable, work: Callable[[], Awaitable[None]]) -> None:
        loop = self._running_loop()

        def begin() -> None:
            task = loop.create_task(work())
            self._tasks[key] = task
            task.add_done_callback(lambda _: self._tasks.pop(key, None))

        loop.call_soon_threadsafe(begin)

    def halt(self, key: Hashable) -> None:
        """Stop work and return once it has ended. Its record must already say that it was cancelled."""
        if self._loop is None:
            return
        with suppress(TimeoutError):
            asyncio.run_coroutine_threadsafe(self._end(key), self._loop).result(10)

    async def _end(self, key: Hashable) -> None:
        task = self._tasks.get(key)
        if task:
            task.cancel()
            await asyncio.wait([task])

    def cancel(self, job_id: int) -> None:
        """Mark the job cancelled, then stop it. Returns once its files are gone."""
        with db_session.SessionLocal() as db:
            job = db.get(GenerationJob, job_id)
            if job is None or not _set_if_active(job_id, db, status="cancelled", stage="Cancelled", progress=None, finished_at=datetime.now(UTC)):
                return
            db.expire_all()
            provider, remote_id = PROVIDERS.get(job.provider), job.remote_id
        if self._loop is None:
            return
        with suppress(TimeoutError):
            asyncio.run_coroutine_threadsafe(self._stop(job_id, provider, remote_id), self._loop).result(10)

    async def _stop(self, job_id: int, provider, remote_id: str | None) -> None:
        await self._end(job_id)
        if provider and remote_id:
            side = asyncio.get_running_loop().create_task(self._cancel_remote(provider, remote_id))
            self._side.add(side)
            side.add_done_callback(self._side.discard)

    async def _cancel_remote(self, provider, remote_id: str) -> None:
        try:
            key = await asyncio.to_thread(credentials.get, provider.credential)
            if key:
                await provider.cancel(key, remote_id)
        except (GenerationError, MediaError) as exc:
            logger.warning("%s did not confirm a cancellation: %s", provider.name, exc.code)

    def shutdown(self) -> None:
        """Stop working. Unfinished jobs keep their status, and `recover` settles them at the next start."""
        with self._lock:
            loop, thread, self._loop, self._thread = self._loop, self._thread, None, None
        if loop is None:
            return

        async def stop_all() -> None:
            tasks = [*self._tasks.values(), *self._side]
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.wait(tasks, timeout=3)

        with suppress(TimeoutError):
            asyncio.run_coroutine_threadsafe(stop_all(), loop).result(4)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(2)
        if not thread.is_alive():
            loop.close()

    async def _run(self, job_id: int) -> None:
        try:
            async with self._slots:
                await self._work(job_id)
        except GenerationError as exc:
            await asyncio.to_thread(_fail, job_id, exc.code, exc.message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # The traceback could contain a request, so only the type of problem is logged.
            logger.error("Generation job %s stopped unexpectedly: %s", job_id, type(exc).__name__)
            await asyncio.to_thread(_fail, job_id, "internal_error", "The generation stopped because of an unexpected problem.")

    async def _work(self, job_id: int) -> None:
        job = await asyncio.to_thread(_begin, job_id)
        if job is None:
            return
        model: Model = job["model"]
        last: tuple | None = None

        async def report(stage: str, progress: float | None = None) -> None:
            nonlocal last
            state = (stage, None if progress is None else round(min(99, max(0, progress)), 1))
            if state != last:
                last = state
                await asyncio.to_thread(_update, job_id, stage=state[0], progress=state[1])

        async def remember(remote_id: str) -> None:
            await asyncio.shield(asyncio.to_thread(_update, job_id, remote_id=remote_id))

        task = Task(model, job["request"], job["key"], job["work"], job["picture"], job["remote_id"], report, remember, job["project_id"])
        try:
            note = None
            try:
                await job["provider"].generate(task)
            except GenerationError as exc:
                finished = [path for path in task.files if path.is_file() and path.stat().st_size]
                if not finished or model.kind != "image" and task.partial is None:
                    raise
                # What already arrived was paid for, so it is kept.
                task.files = finished
                note = task.partial or f"{len(finished)} of {job['request']['count']} pictures arrived. {exc.message}"
            await report("Checking the result")
            finish = asyncio.ensure_future(asyncio.to_thread(_finish, job_id, job["project_id"], job["kind"], task.files, note))
            try:
                await asyncio.shield(finish)
            except asyncio.CancelledError:
                with suppress(GenerationError):
                    await finish
                raise
        finally:
            # Not awaited in a thread: this also runs while the task is being cancelled.
            shutil.rmtree(job["work"], ignore_errors=True)


manager = JobManager()


def recover(db: Session) -> None:
    """Settle jobs left over from the last run: collect finished results where possible, otherwise say what happened."""
    resume = []
    for job in db.scalars(select(GenerationJob).where(GenerationJob.status.in_(ACTIVE)).order_by(GenerationJob.id)).all():
        shutil.rmtree(_work_folder(job.project_id, job.id), ignore_errors=True)
        provider = PROVIDERS.get(job.provider)
        if job.remote_id and provider and provider.can_resume(job.kind):
            resume.append(job.id)
            continue
        job.error = "GeoChronicle closed before this was sent. Nothing was charged." if job.status == "queued" else "GeoChronicle closed before this finished. The provider may still have charged for it."
        job.status, job.stage, job.progress, job.error_code, job.finished_at = "failed", "Failed", None, "interrupted", datetime.now(UTC)
    db.commit()
    for job_id in resume:
        manager.submit(job_id)


def active_jobs(project_id: int, db: Session) -> list[GenerationJob]:
    return list(db.scalars(select(GenerationJob).where(GenerationJob.project_id == project_id, GenerationJob.status.in_(ACTIVE))))


def _checked_request(kind: str, model: Model, provider_name: str, values: dict) -> dict:
    """Refuse anything the model cannot do, instead of silently dropping it."""
    def refuse(message: str) -> MediaError:
        return MediaError("unsupported_option", f"{model.label} {message}")

    prompt = values["prompt"].strip()
    if not prompt:
        raise MediaError("prompt_required", "Write the text to speak." if kind == "speech" else "Describe what to create.")
    if len(prompt) > model.max_prompt:
        raise refuse(f"accepts at most {model.max_prompt:,} characters.")
    has_picture = bool(values["image_asset_id"])
    if has_picture and not model.image_input:
        raise refuse("cannot start from a picture.")
    result = {"prompt": prompt, "negative_prompt": (values["negative_prompt"] or "").strip() or None, "aspect": None, "resolution": None, "quality": None, "count": 1, "duration": None, "audio": False,
              "voice": None, "voice_name": None, "language": None, "speed": 1.0, "style": None, "voice_settings": None, "image_asset_id": values["image_asset_id"], "narration_segment_id": values["narration_segment_id"]}
    if result["negative_prompt"] and not model.negative_prompt:
        raise refuse("has no negative prompt. Describe what to avoid in the prompt itself.")
    aspects = model.image_aspects if has_picture and model.image_aspects else model.aspects
    for name, label, choices in (("aspect", "aspect ratio", aspects), ("resolution", "resolution", model.resolutions), ("duration", "duration", model.durations), ("quality", "quality", model.qualities)):
        value = values[name]
        if choices:
            value = value if value is not None else choices[0]
            if value not in choices:
                raise refuse(f"does not support the {label} {value}{' seconds' if name == 'duration' else ''}.")
            result[name] = value
        elif value is not None:
            raise refuse(f"has no {label} setting.")
    if values["count"] > model.max_count:
        raise refuse(f"creates at most {model.max_count} {'result' if model.max_count == 1 else 'results'} at a time.")
    result["count"] = values["count"]
    if values["audio"] and not model.audio_option:
        raise refuse("has no sound setting.")
    result["audio"] = values["audio"]
    if kind == "speech":
        if not values["voice"]:
            raise MediaError("voice_required", f"Choose a {provider_name} voice.")
        result["voice"], result["voice_name"] = values["voice"], values["voice_name"]
        if values["speed"] != 1 and (model.speed is None or not model.speed[0] <= values["speed"] <= model.speed[1]):
            raise refuse("has no speed setting." if model.speed is None else f"supports a speed from {model.speed[0]} to {model.speed[1]}.")
        result["speed"] = values["speed"]
        for name, supported, label in (("language", model.language, "language setting. It detects the language from the text"), ("style", model.style, "style instructions"), ("voice_settings", model.voice_settings, "voice settings")):
            if values[name] and not supported:
                raise refuse(f"has no {label}.")
            result[name] = values[name] or None
    return result


def create(project: Project, kind: str, provider_id: str, model_id: str, values: dict, db: Session, *, remote_id: str | None = None) -> GenerationJob:
    try:
        provider, model = find_model(provider_id, model_id, kind)
    except GenerationError as exc:
        raise MediaError(exc.code, exc.message) from exc
    if not catalog.is_enabled(provider.id, db):
        raise MediaError("provider_disabled", f"{provider.name} is switched off in Settings.", 409)
    if not credentials.exists(provider.credential):
        raise MediaError("credentials_missing", f"Add an API key for {provider.name} in Settings first.", 409)
    request = _checked_request(kind, model, provider.name, values)
    if request["image_asset_id"]:
        asset = db.get(MediaAsset, request["image_asset_id"])
        if asset is None or asset.project_id != project.id or asset.kind != "image":
            raise MediaError("picture_not_found", "The start picture was not found in this project's media.", 404)
        if not media.is_available(asset):
            raise MediaError("media_missing", f"The media file “{asset.name}” is missing", 404)
    if len(active_jobs(project.id, db)) >= MAX_ACTIVE:
        raise MediaError("too_many_jobs", f"{MAX_ACTIVE} generations are already running. Wait for one to finish.", 409)
    if (db.scalar(select(func.count(GenerationJob.id)).where(GenerationJob.project_id == project.id)) or 0) >= MAX_JOBS:
        raise MediaError("too_many_jobs", f"A project keeps at most {MAX_JOBS} generations. Remove some from the history first.", 409)
    job = GenerationJob(project_id=project.id, kind=kind, provider=provider.id, model=model.id, request=request, remote_id=remote_id)
    db.add(job)
    db.commit()
    db.refresh(job)
    manager.submit(job.id)
    return job


def retry(project: Project, job: GenerationJob, db: Session) -> GenerationJob:
    if job.status in ACTIVE:
        raise MediaError("generation_running", "This generation is still running.", 409)
    provider = PROVIDERS.get(job.provider)
    collect = job.status == "failed" and job.remote_id and job.error_code in COLLECTABLE and provider is not None and provider.can_resume(job.kind)
    return create(project, job.kind, job.provider, job.model, job.request, db, remote_id=job.remote_id if collect else None)


def delete(job: GenerationJob, db: Session) -> None:
    if job.status in ACTIVE:
        raise MediaError("generation_running", "Cancel this generation before removing it.", 409)
    files = list(job.files)
    db.delete(job)
    db.commit()
    for file in files:
        remove_files(file)


def _asset_name(job: GenerationJob, file: GeneratedFile) -> str:
    words = " ".join("".join(char if char.isprintable() and char not in '<>:"/\\|?*' else " " for char in job.request["prompt"]).split())
    title = words.rstrip(".") if len(words) <= 60 else words[:60].rsplit(" ", 1)[0] + "…"
    number = [row.id for row in job.files].index(file.id) + 1 if len(job.files) > 1 else 0
    return f"{title or 'Generated'}{f' ({number})' if number else ''}{Path(file.storage_name).suffix}"


def import_result(file: GeneratedFile, db: Session) -> MediaAsset:
    """Copy a result into the media library. Importing the same result again returns the same asset."""
    if file.asset_id is not None:
        return db.get(MediaAsset, file.asset_id)
    path = file_path(file)
    if not path.is_file():
        raise MediaError("media_missing", "This generated file is missing.", 404)
    job = db.get(GenerationJob, file.job_id)
    origin = {"provider": job.provider, "model": job.model, "prompt": job.request["prompt"][:2000], "voice": job.request.get("voice_name")}
    asset = media.add_to_project(job.project_id, str(path), db, name=_asset_name(job, file), details={"generated": origin})
    file.asset_id = asset.id
    db.commit()
    return asset


def file_out(file: GeneratedFile) -> dict:
    return {"id": file.id, "kind": file.kind, "asset_id": file.asset_id, "size_bytes": file.size_bytes, "duration_ms": file.duration_ms, "width": file.width, "height": file.height, "has_audio": file.has_audio, "available": file_path(file).is_file()}


def _utc(value: datetime | None) -> datetime | None:
    """SQLite returns times without their zone, which the app would take for local time."""
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


def job_out(job: GenerationJob) -> dict:
    provider = PROVIDERS.get(job.provider)
    model = next((model for model in provider.models if model.id == job.model), None) if provider else None
    return {
        "id": job.id, "project_id": job.project_id, "kind": job.kind, "provider": job.provider, "provider_name": provider.name if provider else job.provider, "model": job.model, "model_name": model.label if model else job.model,
        "status": job.status, "stage": job.stage, "progress": job.progress, "request": job.request, "error_code": job.error_code, "error": job.error,
        "created_at": _utc(job.created_at), "finished_at": _utc(job.finished_at), "files": [file_out(file) for file in job.files],
    }
