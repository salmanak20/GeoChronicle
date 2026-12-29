"""Phase 5 geographic visualization — regions and research/claim links."""
from alembic import op
import sqlalchemy as sa

revision = "0005_geo_regions_and_links"
down_revision = "0004_geographic_visualization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "geo_regions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scene_id", sa.Integer(), sa.ForeignKey("geo_scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("place_id", sa.Integer(), sa.ForeignKey("geo_places.id", ondelete="SET NULL"), nullable=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("claims.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("research_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("region_type", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("boundary_status", sa.String(32), nullable=False, server_default="reference"),
        sa.Column("description", sa.Text()),
        sa.Column("geojson", sa.JSON(), nullable=False),
        sa.Column("fill_color", sa.String(16), nullable=False, server_default="#c4a568"),
        sa.Column("fill_opacity", sa.Float(), nullable=False, server_default="0.28"),
        sa.Column("stroke_color", sa.String(16), nullable=False, server_default="#c4a568"),
        sa.Column("stroke_width", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("visible", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "region_type IN ('country','administrative','historical_territory','disputed_territory','custom')",
            name="ck_geo_regions_type",
        ),
        sa.CheckConstraint(
            "boundary_status IN ('reference','historical','disputed','illustrative')",
            name="ck_geo_regions_boundary_status",
        ),
        sa.CheckConstraint("fill_opacity >= 0.0 AND fill_opacity <= 1.0", name="ck_geo_regions_fill_opacity"),
        sa.CheckConstraint("stroke_width >= 0 AND stroke_width <= 20", name="ck_geo_regions_stroke_width"),
    )
    op.create_index("ix_geo_regions_scene_id", "geo_regions", ["scene_id"])
    op.create_index("ix_geo_regions_place_id", "geo_regions", ["place_id"])

    with op.batch_alter_table("geo_places") as batch_op:
        batch_op.add_column(sa.Column("claim_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("source_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_geo_places_claim_id", "claims", ["claim_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key("fk_geo_places_source_id", "research_sources", ["source_id"], ["id"], ondelete="SET NULL")

    with op.batch_alter_table("geo_routes") as batch_op:
        batch_op.add_column(sa.Column("claim_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("source_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_geo_routes_claim_id", "claims", ["claim_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key("fk_geo_routes_source_id", "research_sources", ["source_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("geo_routes") as batch_op:
        batch_op.drop_constraint("fk_geo_routes_source_id", type_="foreignkey")
        batch_op.drop_constraint("fk_geo_routes_claim_id", type_="foreignkey")
        batch_op.drop_column("source_id")
        batch_op.drop_column("claim_id")

    with op.batch_alter_table("geo_places") as batch_op:
        batch_op.drop_constraint("fk_geo_places_source_id", type_="foreignkey")
        batch_op.drop_constraint("fk_geo_places_claim_id", type_="foreignkey")
        batch_op.drop_column("source_id")
        batch_op.drop_column("claim_id")

    op.drop_index("ix_geo_regions_place_id", table_name="geo_regions")
    op.drop_index("ix_geo_regions_scene_id", table_name="geo_regions")
    op.drop_table("geo_regions")
