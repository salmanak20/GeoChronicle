"""Database health and backups."""
from fastapi import APIRouter, Depends

from app.api.routes.health import authorize
from app.core.config import settings
from app.services import backup
from app.services.media import MediaError

router = APIRouter(prefix="/system", tags=["system"], dependencies=[Depends(authorize)])


@router.get("/database")
def database_status() -> dict:
    file = settings.database_file()
    if file is None:
        raise MediaError("backup_unavailable", "Backups need a database stored in a file.")
    return {"revision": backup.current_revision(file), "size_bytes": file.stat().st_size, "problems": backup.integrity(file), "backups": backup.listing()}


@router.post("/backups", status_code=201)
def create_backup() -> dict:
    return backup.create("manual")
