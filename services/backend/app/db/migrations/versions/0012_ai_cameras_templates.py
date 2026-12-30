"""Phase 8: AI generation jobs, animated map cameras, map pictures, and timeline templates. Adds only."""
from alembic import op
import sqlalchemy as sa

revision = "0012_ai_cameras_templates"
down_revision = "0011_advanced_editing"
branch_labels = None
depends_on = None


def _created() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _updated() -> sa.Column:
    return sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.add_column("geo_scenes", sa.Column("camera", sa.JSON(), nullable=True))
    op.add_column("geo_scenes", sa.Column("overlays", sa.JSON(), nullable=True))
    op.add_column("production_timelines", sa.Column("defaults", sa.JSON(), nullable=True))
    op.create_table(
        "generation_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(120), nullable=False, server_default="Waiting to start"),
        sa.Column("progress", sa.Float(), nullable=True),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("remote_id", sa.String(300), nullable=True),
        sa.Column("error_code", sa.String(60), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        _created(),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('image','video','speech')", name="ck_generation_jobs_kind"),
        sa.CheckConstraint("status IN ('queued','running','completed','failed','cancelled')", name="ck_generation_jobs_status"),
    )
    op.create_index("ix_generation_jobs_project_id", "generation_jobs", ["project_id"])
    op.create_index("ix_generation_jobs_status", "generation_jobs", ["status"])
    op.create_table(
        "generated_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("storage_name", sa.String(80), nullable=False, unique=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=False, server_default="0"),
        _created(),
        sa.CheckConstraint("kind IN ('image','video','audio')", name="ck_generated_files_kind"),
    )
    for column in ("job_id", "project_id", "asset_id"):
        op.create_index(f"ix_generated_files_{column}", "generated_files", [column])
    op.create_table(
        "timeline_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(600), nullable=False, server_default=""),
        sa.Column("category", sa.String(60), nullable=False, server_default="Custom"),
        sa.Column("document", sa.JSON(), nullable=False),
        _created(), _updated(),
    )
    op.create_table(
        "camera_presets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("camera", sa.JSON(), nullable=False),
        _created(),
    )


def downgrade() -> None:
    # Projects, media, scenes, and timelines stay. Files that were imported remain in the media library.
    for table in ("camera_presets", "timeline_templates", "generated_files", "generation_jobs"):
        op.drop_table(table)
    op.drop_column("production_timelines", "defaults")
    op.drop_column("geo_scenes", "overlays")
    op.drop_column("geo_scenes", "camera")
