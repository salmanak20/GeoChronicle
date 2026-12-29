"""Persist marker layer assignment and layer lock state."""
from alembic import op
import sqlalchemy as sa

revision = "0006_geo_layer_locking"
down_revision = "0005_geo_regions_and_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("geo_layers") as batch:
        batch.add_column(sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("geo_markers") as batch:
        batch.add_column(sa.Column("layer_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_geo_markers_layer_id_geo_layers", "geo_layers", ["layer_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_geo_markers_layer_id", ["layer_id"])


def downgrade() -> None:
    with op.batch_alter_table("geo_markers") as batch:
        batch.drop_index("ix_geo_markers_layer_id")
        batch.drop_constraint("fk_geo_markers_layer_id_geo_layers", type_="foreignkey")
        batch.drop_column("layer_id")
    with op.batch_alter_table("geo_layers") as batch:
        batch.drop_column("locked")
