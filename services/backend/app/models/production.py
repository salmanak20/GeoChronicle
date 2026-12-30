"""Production models: managed media, timelines, and render jobs (Phase 6), with effects, text, and chapters (Phase 7)."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (CheckConstraint("kind IN ('image','video','audio','subtitle')", name="ck_media_assets_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Generated file name inside the project's managed media folder; never a user-supplied path.
    storage_name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    duration_ms: Mapped[int | None] = mapped_column()
    width: Mapped[int | None] = mapped_column()
    height: Mapped[int | None] = mapped_column()
    has_audio: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductionTimeline(Base):
    __tablename__ = "production_timelines"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Incremented on every save so a stale copy cannot overwrite newer work.
    revision: Mapped[int] = mapped_column(nullable=False, default=1)
    subtitle_style: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    export_settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    chapters: Mapped[list | None] = mapped_column(JSON)
    # Styles that a template suggests for clips added later.
    defaults: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TimelineTrack(Base):
    __tablename__ = "timeline_tracks"
    __table_args__ = (CheckConstraint("kind IN ('visual','audio','subtitle')", name="ck_timeline_tracks_kind"),)
    # Client-generated IDs are only unique inside their timeline, so they cannot address another project's rows.
    timeline_id: Mapped[int] = mapped_column(ForeignKey("production_timelines.id", ondelete="CASCADE"), primary_key=True)
    uid: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    position: Mapped[int] = mapped_column(nullable=False)
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    volume: Mapped[float] = mapped_column(Float(), nullable=False, default=1.0, server_default="1")
    # A narration track lowers every track that has "duck" set while it is heard.
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="standard", server_default="standard")
    duck: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")


class TimelineClip(Base):
    __tablename__ = "timeline_clips"
    __table_args__ = (
        ForeignKeyConstraint(["timeline_id", "track_uid"], ["timeline_tracks.timeline_id", "timeline_tracks.uid"], ondelete="CASCADE", name="fk_timeline_clips_track"),
        CheckConstraint("kind IN ('asset','storyboard_scene','geo_scene','narration','subtitle','text')", name="ck_timeline_clips_kind"),
        CheckConstraint("start_ms >= 0 AND duration_ms > 0 AND source_in_ms >= 0", name="ck_timeline_clips_timing"),
    )
    timeline_id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(40), primary_key=True)
    track_uid: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    # References to project content. They become null when the source is deleted, which the timeline reports.
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"), index=True)
    storyboard_scene_id: Mapped[int | None] = mapped_column(ForeignKey("storyboard_scenes.id", ondelete="SET NULL"), index=True)
    geo_scene_id: Mapped[int | None] = mapped_column(ForeignKey("geo_scenes.id", ondelete="SET NULL"), index=True)
    narration_segment_id: Mapped[int | None] = mapped_column(ForeignKey("narration_segments.id", ondelete="SET NULL"), index=True)
    label: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    start_ms: Mapped[int] = mapped_column(nullable=False)
    duration_ms: Mapped[int] = mapped_column(nullable=False)
    source_in_ms: Mapped[int] = mapped_column(nullable=False, default=0)
    volume: Mapped[float] = mapped_column(Float(), nullable=False, default=1.0)
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fade_in_ms: Mapped[int] = mapped_column(nullable=False, default=0)
    fade_out_ms: Mapped[int] = mapped_column(nullable=False, default=0)
    crossfade_ms: Mapped[int] = mapped_column(nullable=False, default=0)
    fit: Mapped[str] = mapped_column(String(12), nullable=False, default="contain")
    # Null means no effects, which is how every Phase 6 clip reads.
    effects: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    text_style: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class RenderJob(Base):
    __tablename__ = "render_jobs"
    __table_args__ = (
        CheckConstraint("kind IN ('final','preview')", name="ck_render_jobs_kind"),
        CheckConstraint("status IN ('queued','running','completed','failed','cancelled')", name="ck_render_jobs_status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    timeline_id: Mapped[int | None] = mapped_column(ForeignKey("production_timelines.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(80), nullable=False, default="Waiting to start")
    progress: Mapped[float] = mapped_column(Float(), nullable=False, default=0.0)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_name: Mapped[str | None] = mapped_column(String(80))
    output: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(500))
    diagnostics: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
