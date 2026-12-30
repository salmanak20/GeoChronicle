from sqlalchemy import inspect
from app.db.session import configure_database, init_db
from app.models import Project, ApplicationSettings, ProviderConfiguration

PHASE_1_TO_4_TABLES = {
    'projects', 'application_settings', 'provider_configurations',
    'research_sessions', 'research_sources', 'claims', 'claim_sources',
    'fact_check_results', 'script_documents', 'script_sections',
    'script_versions', 'storyboards', 'storyboard_scenes', 'narration_segments',
}
PHASE_5_TABLES = {'geo_scenes', 'geo_places', 'geo_markers', 'geo_routes', 'geo_regions', 'geo_layers'}
PHASE_6_TABLES = {"media_assets", "production_timelines", "timeline_tracks", "timeline_clips", "render_jobs"}
PHASE_8_TABLES = {"generation_jobs", "generated_files", "timeline_templates", "camera_presets"}
PHASE_9_TABLES = {"ai_tasks", "ai_usage"}
EXPECTED_TABLES = PHASE_1_TO_4_TABLES | PHASE_5_TABLES | PHASE_6_TABLES | PHASE_8_TABLES | PHASE_9_TABLES


def test_models_and_constraints(tmp_path):
    engine = configure_database(f"sqlite:///{tmp_path / 'models.db'}")
    init_db()
    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES


def test_storyboard_scene_section_key_repair_migration(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from app.core.config import settings

    database = tmp_path / "drifted-phase4.db"
    url = f"sqlite:///{database.as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0006_geo_layer_locking')"))
        connection.execute(text("CREATE TABLE storyboards (id INTEGER PRIMARY KEY, script_id INTEGER NOT NULL, schema_version VARCHAR(12) NOT NULL)"))
        connection.execute(text("INSERT INTO storyboards (id, script_id, schema_version) VALUES (1, 1, '1.1')"))
        connection.execute(text("CREATE TABLE storyboard_scenes (id INTEGER PRIMARY KEY, storyboard_id INTEGER NOT NULL, scene_number INTEGER NOT NULL, title VARCHAR(200) NOT NULL)"))
        connection.execute(text("INSERT INTO storyboard_scenes (id, storyboard_id, scene_number, title) VALUES (1, 1, 1, 'Preserved scene')"))
        # Every real database at revision 0006 has this table; migration 0012 adds columns to it.
        connection.execute(text("CREATE TABLE geo_scenes (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, title VARCHAR(200) NOT NULL)"))
        connection.execute(text("CREATE TABLE claims (id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, text TEXT NOT NULL)"))  # The same holds for migration 0013.
        connection.execute(text("INSERT INTO claims (id, session_id, text) VALUES (1, 1, 'Preserved claim')"))
        connection.execute(text("CREATE TABLE script_sections (id INTEGER PRIMARY KEY, script_id INTEGER NOT NULL, section_key VARCHAR(40) NOT NULL, title VARCHAR(160) NOT NULL, content TEXT NOT NULL, position INTEGER NOT NULL)"))
        connection.execute(text("INSERT INTO script_sections (id, script_id, section_key, title, content, position) VALUES (1, 1, 'hook', 'Hook', 'Preserved script', 0)"))

    config = Config("alembic.ini")
    command.upgrade(config, "head")

    with engine.connect() as connection:
        columns = {row[1] for row in connection.execute(text("PRAGMA table_info(storyboard_scenes)"))}
        assert "script_section_key" in columns
        assert connection.execute(text("SELECT title, script_section_key FROM storyboard_scenes WHERE id = 1")).one() == ("Preserved scene", None)
        section_columns = {row[1] for row in connection.execute(text("PRAGMA table_info(script_sections)"))}
        assert "approved" in section_columns
        assert connection.execute(text("SELECT content, approved FROM script_sections WHERE id = 1")).one() == ("Preserved script", 0)
        assert connection.execute(text("SELECT script_id, schema_version, title, description FROM storyboards WHERE id = 1")).one() == (1, "1.1", None, None)
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0013_ai_engine"
        assert connection.execute(text("SELECT text, uncertainty FROM claims WHERE id = 1")).one() == ("Preserved claim", None)

    command.downgrade(config, "0008_script_section_approval")
    with engine.connect() as connection:
        assert {row[1] for row in connection.execute(text("PRAGMA table_info(storyboards)"))} == {"id", "script_id", "schema_version"}
        assert connection.execute(text("SELECT schema_version FROM storyboards WHERE id = 1")).scalar_one() == "1.1"
