"""Phase 7 advanced editing: clip effects, text clips, track mixing and locking, and chapters."""
from alembic import op
import sqlalchemy as sa

revision = "0011_advanced_editing"
down_revision = "0010_video_production"
branch_labels = None
depends_on = None

REFERENCES = {"asset_id": "media_assets", "storyboard_scene_id": "storyboard_scenes", "geo_scene_id": "geo_scenes", "narration_segment_id": "narration_segments"}
PHASE_6_COLUMNS = (
    "timeline_id, uid, track_uid, kind, asset_id, storyboard_scene_id, geo_scene_id, narration_segment_id, label, text, start_ms, duration_ms, source_in_ms, "
    "volume, muted, fade_in_ms, fade_out_ms, crossfade_ms, fit"
)


def _rebuild_clips(kinds: str, *extra: sa.Column) -> None:
    """SQLite cannot change a CHECK constraint, so the table is copied. No other table refers to it."""
    op.create_table(
        "timeline_clips_new",
        sa.Column("timeline_id", sa.Integer(), primary_key=True),
        sa.Column("uid", sa.String(40), primary_key=True),
        sa.Column("track_uid", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        *(sa.Column(column, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL")) for column, table in REFERENCES.items()),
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
        *extra,
        sa.ForeignKeyConstraint(["timeline_id", "track_uid"], ["timeline_tracks.timeline_id", "timeline_tracks.uid"], ondelete="CASCADE", name="fk_timeline_clips_track"),
        sa.CheckConstraint(f"kind IN ({kinds})", name="ck_timeline_clips_kind"),
        sa.CheckConstraint("start_ms >= 0 AND duration_ms > 0 AND source_in_ms >= 0", name="ck_timeline_clips_timing"),
    )
    op.execute(f"INSERT INTO timeline_clips_new ({PHASE_6_COLUMNS}) SELECT {PHASE_6_COLUMNS} FROM timeline_clips")
    op.drop_table("timeline_clips")
    op.rename_table("timeline_clips_new", "timeline_clips")
    for column in REFERENCES:
        op.create_index(f"ix_timeline_clips_{column}", "timeline_clips", [column])


def upgrade() -> None:
    op.add_column("production_timelines", sa.Column("chapters", sa.JSON(), nullable=True))
    op.add_column("timeline_tracks", sa.Column("locked", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("timeline_tracks", sa.Column("volume", sa.Float(), nullable=False, server_default="1"))
    op.add_column("timeline_tracks", sa.Column("role", sa.String(16), nullable=False, server_default="standard"))
    op.add_column("timeline_tracks", sa.Column("duck", sa.Boolean(), nullable=False, server_default="0"))
    _rebuild_clips("'asset','storyboard_scene','geo_scene','narration','subtitle','text'", sa.Column("effects", sa.JSON(), nullable=True), sa.Column("text_style", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Phase 6 has no text clips and no effects, so only that information is lost.
    op.execute("DELETE FROM timeline_clips WHERE kind = 'text'")
    _rebuild_clips("'asset','storyboard_scene','geo_scene','narration','subtitle'")
    for column in ("duck", "role", "volume", "locked"):
        op.drop_column("timeline_tracks", column)
    op.drop_column("production_timelines", "chapters")
