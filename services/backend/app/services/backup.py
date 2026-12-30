"""Database integrity checks and backups. Backups are made with SQLite's own online backup."""
import logging
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import settings
from app.services.media import MediaError

logger = logging.getLogger("geochronicle.backup")
KEEP_AUTOMATIC = 5
_NAME = re.compile(r"^geochronicle-(\d{8}-\d{12})-(before-update|manual)\.db$")


class DatabaseDamaged(RuntimeError):
    pass


class DatabaseTooNew(RuntimeError):
    pass


def backups_dir() -> Path:
    file = settings.database_file()
    if file is None:
        raise MediaError("backup_unavailable", "Backups need a database stored in a file.")
    return file.parent / "backups"


def _read_only(file: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True, timeout=10)


def integrity(file: Path) -> list[str]:
    """Problems SQLite reports for this file. An empty list means the database is sound."""
    try:
        with closing(_read_only(file)) as connection:
            problems = [row[0] for row in connection.execute("PRAGMA integrity_check(20)") if row[0] != "ok"]
            broken = connection.execute("PRAGMA foreign_key_check").fetchmany(20)
    except sqlite3.DatabaseError as exc:
        return [str(exc)]
    return problems + [f"{table} row {row} refers to a missing {parent} row" for table, row, parent, _ in broken]


def current_revision(file: Path) -> str | None:
    if not file.is_file() or not file.stat().st_size:
        return None
    try:
        with closing(_read_only(file)) as connection:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'").fetchone():
                return None
            row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError as exc:
        raise DatabaseDamaged(str(exc)) from exc
    return row[0] if row else None


def create(reason: str) -> dict:
    source = settings.database_file()
    if source is None or not source.is_file():
        raise MediaError("backup_unavailable", "There is no database file to back up.")
    folder = backups_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"geochronicle-{datetime.now(UTC):%Y%m%d-%H%M%S%f}-{reason}.db"
    partial = target.with_suffix(".partial")
    try:
        with closing(_read_only(source)) as origin, closing(sqlite3.connect(partial)) as copy:
            origin.backup(copy)
        # A backup that cannot be read back is worse than none, because it would be trusted.
        with closing(_read_only(partial)) as copy:
            if copy.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                raise MediaError("backup_failed", "The backup could not be verified, so it was discarded.", 500)
        partial.replace(target)
    except (OSError, sqlite3.Error) as exc:
        raise MediaError("backup_failed", "The database could not be backed up. Check the free space on this drive.", 500) from exc
    finally:
        partial.unlink(missing_ok=True)
    if reason == "before-update":
        for old in [row for row in listing() if row["reason"] == reason][KEEP_AUTOMATIC:]:
            (folder / old["name"]).unlink(missing_ok=True)
    return _describe(target)


def _describe(file: Path) -> dict:
    stamp, reason = _NAME.match(file.name).groups()
    created = datetime.strptime(stamp, "%Y%m%d-%H%M%S%f").replace(tzinfo=UTC)
    return {"name": file.name, "reason": reason, "created_at": created, "size_bytes": file.stat().st_size}


def listing() -> list[dict]:
    folder = backups_dir()
    if not folder.is_dir():
        return []
    return [_describe(file) for file in sorted(folder.iterdir(), key=lambda file: file.name, reverse=True) if _NAME.match(file.name)]


def prepare_for_migration(known_revisions: set[str], head: str) -> None:
    """Refuse damaged or newer databases, and back up before changing an existing one."""
    file = settings.database_file()
    if file is None or not file.is_file() or not file.stat().st_size:
        return
    revision = current_revision(file)
    if revision is not None and revision not in known_revisions:
        raise DatabaseTooNew("This library was last used with a newer version of GeoChronicle.")
    if revision == head:
        return
    try:
        with closing(_read_only(file)) as connection:
            state = connection.execute("PRAGMA quick_check(1)").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        raise DatabaseDamaged(str(exc)) from exc
    if state != "ok":
        raise DatabaseDamaged(state)
    saved = create("before-update")
    logger.info("Backed up the database as %s before updating it", saved["name"])
