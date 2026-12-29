"""Phase 6 video production: managed media, timelines, and render jobs. Adds tables only."""
from alembic import op
import sqlalchemy as sa

revision = "0010_video_production"
down_revision = "0009_storyboard_details"
branch_labels = None
depends_on = None


def _created(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("storage_name", sa.String(80), nullable=False, unique=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()),
        sa.Column("has_audio", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("details", sa.JSON(), nullable=False),
        _created(),
        sa.CheckConstraint("kind IN ('image','video','audio','subtitle')", name="ck_media_assets_kind"),
    )
    op.create_index("ix_media_assets_project_id", "media_assets", ["project_id"])

    op.create_table(
        "production_timelines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("subtitle_style", sa.JSON(), nullable=False),
        sa.Column("export_settings", sa.JSON(), nullable=False),
        _created(),
        _created("updated_at"),
    )
    op.create_index("ix_production_timelines_project_id", "production_timelines", ["project_id"])

    op.create_table(
        "timeline_tracks",
        sa.Column("timeline_id", sa.Integer(), sa.ForeignKey("production_timelines.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("uid", sa.String(40), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("muted", sa.Boolean(), nullable=False, server_default="0"),
        sa.CheckConstraint("kind IN ('visual','audio','subtitle')", name="ck_timeline_tracks_kind"),
    )

    op.create_table(
        "timeline_clips",
        sa.Column("timeline_id", sa.Integer(), primary_key=True),
        sa.Column("uid", sa.String(40), primary_key=True),
        sa.Column("track_uid", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("media_assets.id", ondelete="SET NULL")),
        sa.Column("storyboard_scene_id", sa.Integer(), sa.ForeignKey("storyboard_scenes.id", ondelete="SET NULL")),
        sa.Column("geo_scene_id", sa.Integer(), sa.ForeignKey("geo_scenes.id", ondelete="SET NULL")),
        sa.Column("narration_segment_id", sa.Integer(), sa.ForeignKey("narration_segments.id", ondelete="SET NULL")),
        sa.Column("label", sa.String(300), nullable=False, server_default=""),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("source_in_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("volume", sa.Float(), nullable=False, server_default="1"),
        sa.Column("muted", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("fade_in_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fade_out_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("crossfade_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fit", sa.String(12), nullable=False, server_default="contain"),
        sa.ForeignKeyConstraint(["timeline_id", "track_uid"], ["timeline_tracks.timeline_id", "timeline_tracks.uid"], ondelete="CASCADE", name="fk_timeline_clips_track"),
        sa.CheckConstraint("kind IN ('asset','storyboard_scene','geo_scene','narration','subtitle')", name="ck_timeline_clips_kind"),
        sa.CheckConstraint("start_ms >= 0 AND duration_ms > 0 AND source_in_ms >= 0", name="ck_timeline_clips_timing"),
    )
    for column in ("asset_id", "storyboard_scene_id", "geo_scene_id", "narration_segment_id"):
        op.create_index(f"ix_timeline_clips_{column}", "timeline_clips", [column])

    op.create_table(
        "render_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("timeline_id", sa.Integer(), sa.ForeignKey("production_timelines.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(80), nullable=False, server_default="Waiting to start"),
        sa.Column("progress", sa.Float(), nullable=False, server_default="0"),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("output_name", sa.String(80)),
        sa.Column("output", sa.JSON()),
        sa.Column("error", sa.String(500)),
        sa.Column("diagnostics", sa.Text()),
        _created(),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('final','preview')", name="ck_render_jobs_kind"),
        sa.CheckConstraint("status IN ('queued','running','completed','failed','cancelled')", name="ck_render_jobs_status"),
    )
    for column in ("project_id", "timeline_id", "status"):
        op.create_index(f"ix_render_jobs_{column}", "render_jobs", [column])


def downgrade() -> None:
    for table in ("render_jobs", "timeline_clips", "timeline_tracks", "production_timelines", "media_assets"):
        op.drop_table(table)
