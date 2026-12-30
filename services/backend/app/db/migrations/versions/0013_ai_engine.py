"""Phase 9: text tasks, token counts, map suggestions for scenes, and doubts about claims. Adds only."""
from alembic import op
import sqlalchemy as sa

revision = "0013_ai_engine"
down_revision = "0012_ai_cameras_templates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty in every existing row, so nothing that was saved before changes.
    op.add_column("claims", sa.Column("uncertainty", sa.String(500), nullable=True))
    op.add_column("storyboard_scenes", sa.Column("map_plan", sa.JSON(), nullable=True))
    op.create_table(
        "ai_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task", sa.String(20), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(60), nullable=True),
        sa.Column("message", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('running','completed','failed','cancelled')", name="ck_ai_tasks_status"),
    )
    op.create_index("ix_ai_tasks_project_id", "ai_tasks", ["project_id"])
    op.create_index("ix_ai_tasks_status", "ai_tasks", ["status"])
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ai_usage_project_id", "ai_usage", ["project_id"])
    op.create_index("ix_ai_usage_created_at", "ai_usage", ["created_at"])


def downgrade() -> None:
    # Scripts and storyboards that a task created stay. Analysis and checking reports are lost.
    op.drop_table("ai_usage")
    op.drop_table("ai_tasks")
    op.drop_column("storyboard_scenes", "map_plan")
    op.drop_column("claims", "uncertainty")
