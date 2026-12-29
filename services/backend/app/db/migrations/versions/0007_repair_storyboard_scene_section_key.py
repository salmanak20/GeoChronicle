"""Repair storyboard scene section key on databases created from an older 0003."""
from alembic import op
import sqlalchemy as sa

revision = "0007_storyboard_scene_section_key"
down_revision = "0006_geo_layer_locking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("storyboard_scenes")}
    if "script_section_key" not in columns:
        op.add_column("storyboard_scenes", sa.Column("script_section_key", sa.String(length=40), nullable=True))


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("storyboard_scenes")}
    if "script_section_key" in columns:
        op.drop_column("storyboard_scenes", "script_section_key")
