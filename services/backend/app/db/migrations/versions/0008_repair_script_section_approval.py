"""Repair the reviewer approval field on older Phase 4 databases."""
from alembic import op
import sqlalchemy as sa

revision = "0008_script_section_approval"
down_revision = "0007_storyboard_scene_section_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("script_sections")}
    if "approved" not in columns:
        op.add_column("script_sections", sa.Column("approved", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("script_sections")}
    if "approved" in columns:
        op.drop_column("script_sections", "approved")
