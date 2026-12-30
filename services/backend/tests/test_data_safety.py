"""The real library must be unreachable from tests, and updates must never lose data."""
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import text

from app.core import paths
from app.core.config import Settings, settings
from app.db.session import configure_database
from app.main import migrate_database
from app.services import backup

REAL = paths.default_data_dir()


@pytest.fixture
def library(tmp_path, monkeypatch):
    file = tmp_path / "library" / "geochronicle.db"
    file.parent.mkdir()
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{file.as_posix()}")
    return file


def alembic_to(revision: str):
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config("alembic.ini"), revision)


@pytest.mark.parametrize("values", [
    {"data_dir": str(REAL)}, {"data_dir": ""}, {"database_url": f"sqlite:///{(REAL / 'geochronicle.db').as_posix()}"},
    {"database_url": f"sqlite:///{(REAL / 'x' / '..' / 'geochronicle.db').as_posix()}"}, {"database_url": f"sqlite:///{str(REAL / 'geochronicle.db').upper()}"},
])
def test_the_real_database_is_refused_while_testing(values):
    with pytest.raises(paths.UnsafeDataPath):
        Settings(**{"data_dir": "", **values}).resolved_database_url()


def test_real_media_and_direct_engines_are_refused():
    with pytest.raises(paths.UnsafeDataPath):
        Settings(media_dir=str(REAL / "media")).resolved_media_dir()
    with pytest.raises(paths.UnsafeDataPath):
        configure_database(f"sqlite:///{(REAL / 'geochronicle.db').as_posix()}")


def test_defaults_under_test_are_temporary():
    assert REAL.resolve() not in Path(Settings().resolved_database_url().removeprefix("sqlite:///")).resolve().parents
    assert Settings(data_dir="C:/Somewhere/Else").resolved_media_dir() == Path("C:/Somewhere/Else/media")


def test_an_update_backs_up_and_preserves_the_library(library):
    alembic_to("0011_advanced_editing")
    with closing(sqlite3.connect(library)) as db:
        db.execute("INSERT INTO projects (id, name, status) VALUES (7, 'Durand Line', 'draft')")
        db.execute("INSERT INTO media_assets (id, project_id, kind, name, storage_name, size_bytes, has_audio, details) VALUES (3, 7, 'image', 'map.png', 'a.png', 10, 0, '{}')")
        db.execute("INSERT INTO geo_scenes (id, project_id, name, center_lat, center_lon, zoom, bearing, pitch, aspect_ratio, schema_version) VALUES (4, 7, 'Border', 31, 66, 4, 0, 0, '16:9', '1.0')")
        db.commit()
    migrate_database(configure_database())
    saved = backup.listing()
    assert [row["reason"] for row in saved] == ["before-update"]
    copy = backup.backups_dir() / saved[0]["name"]
    assert backup.current_revision(copy) == "0011_advanced_editing" and backup.integrity(copy) == []
    for file in (library, copy):
        with closing(sqlite3.connect(file)) as db:
            assert db.execute("SELECT p.name, m.name, g.name FROM projects p JOIN media_assets m ON m.project_id = p.id JOIN geo_scenes g ON g.project_id = p.id").fetchall() == [("Durand Line", "map.png", "Border")]
    assert backup.integrity(library) == []
    # Starting again without a pending update makes no further copy.
    migrate_database(configure_database())
    assert len(backup.listing()) == 1


def test_a_new_library_needs_no_backup(library):
    migrate_database(configure_database())
    assert backup.listing() == [] and backup.integrity(library) == []


def test_a_library_from_a_newer_version_is_left_alone(library):
    migrate_database(configure_database())
    with closing(sqlite3.connect(library)) as db:
        db.execute("UPDATE alembic_version SET version_num = '9999_future'")
        db.commit()
    before = library.read_bytes()
    with pytest.raises(backup.DatabaseTooNew):
        migrate_database(configure_database())
    assert library.read_bytes() == before


def test_a_damaged_library_is_reported_and_not_rewritten(library):
    library.write_bytes(b"This is not a database. " * 400)
    before = library.read_bytes()
    with pytest.raises(backup.DatabaseDamaged):
        migrate_database(configure_database())
    assert library.read_bytes() == before and backup.integrity(library)


def test_a_failed_update_keeps_the_previous_schema(library, monkeypatch):
    alembic_to("0011_advanced_editing")
    monkeypatch.setattr("alembic.command.upgrade", lambda *_: (_ for _ in ()).throw(RuntimeError("stopped")))
    with pytest.raises(RuntimeError):
        migrate_database(configure_database())
    assert backup.current_revision(library) == "0011_advanced_editing" and len(backup.listing()) == 1


def test_only_the_newest_automatic_backups_are_kept(library):
    migrate_database(configure_database())
    manual = backup.create("manual")
    names = [backup.create("before-update")["name"] for _ in range(backup.KEEP_AUTOMATIC + 2)]
    kept = [row["name"] for row in backup.listing()]
    assert manual["name"] in kept and len(kept) == backup.KEEP_AUTOMATIC + 1 and names[-1] in kept


def test_integrity_reports_rows_that_lost_their_parent(library):
    engine = configure_database()
    migrate_database(engine)
    engine.dispose()
    with closing(sqlite3.connect(library)) as db:
        db.execute("INSERT INTO media_assets (project_id, kind, name, storage_name, size_bytes, has_audio, details) VALUES (99, 'image', 'x', 'x', 1, 0, '{}')")
        db.commit()
    assert "missing projects" in backup.integrity(library)[0]
    with configure_database().connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
