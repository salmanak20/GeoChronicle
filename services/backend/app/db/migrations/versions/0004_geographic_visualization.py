"""Phase 5 geographic visualization — places, scenes, markers, routes, layers."""
from alembic import op
import sqlalchemy as sa

revision = "0004_geographic_visualization"
down_revision = "0003_content_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "geo_scenes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("storyboard_scene_id", sa.Integer(), sa.ForeignKey("storyboard_scenes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("center_lat", sa.Float(), nullable=False, server_default="20.0"),
        sa.Column("center_lon", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("zoom", sa.Float(), nullable=False, server_default="2.0"),
        sa.Column("bearing", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("pitch", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("aspect_ratio", sa.String(8), nullable=False, server_default="16:9"),
        sa.Column("schema_version", sa.String(12), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("center_lat >= -90 AND center_lat <= 90", name="ck_geo_scenes_lat"),
        sa.CheckConstraint("center_lon >= -180 AND center_lon <= 180", name="ck_geo_scenes_lon"),
        sa.CheckConstraint("zoom >= 0 AND zoom <= 22", name="ck_geo_scenes_zoom"),
        sa.CheckConstraint("aspect_ratio IN ('16:9','4:3','1:1','9:16','21:9')", name="ck_geo_scenes_aspect"),
    )
    op.create_index("ix_geo_scenes_project_id", "geo_scenes", ["project_id"])
    op.create_index("ix_geo_scenes_storyboard_scene_id", "geo_scenes", ["storyboard_scene_id"])

    op.create_table(
        "geo_places",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("country", sa.String(120)),
        sa.Column("place_type", sa.String(32), nullable=False, server_default="other"),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_geo_places_lat"),
        sa.CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_geo_places_lon"),
        sa.CheckConstraint("place_type IN ('city','country','region','landmark','strategic','other')", name="ck_geo_places_type"),
    )
    op.create_index("ix_geo_places_project_id", "geo_places", ["project_id"])

    op.create_table(
        "geo_markers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scene_id", sa.Integer(), sa.ForeignKey("geo_scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("place_id", sa.Integer(), sa.ForeignKey("geo_places.id", ondelete="SET NULL"), nullable=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("claims.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("research_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("label", sa.String(300), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="other"),
        sa.Column("color", sa.String(16), nullable=False, server_default="#e74c3c"),
        sa.Column("size", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("visible", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("icon", sa.String(80)),
        sa.CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_geo_markers_lat"),
        sa.CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_geo_markers_lon"),
        sa.CheckConstraint("category IN ('capital','city','military','economic','cultural','event','route_point','other')", name="ck_geo_markers_category"),
    )
    op.create_index("ix_geo_markers_scene_id", "geo_markers", ["scene_id"])
    op.create_index("ix_geo_markers_place_id", "geo_markers", ["place_id"])

    op.create_table(
        "geo_routes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scene_id", sa.Integer(), sa.ForeignKey("geo_scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("route_type", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("direction", sa.String(16)),
        sa.Column("color", sa.String(16), nullable=False, server_default="#3498db"),
        sa.Column("width", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("line_style", sa.String(16), nullable=False, server_default="solid"),
        sa.Column("points", sa.JSON(), nullable=False),
        sa.Column("animation_meta", sa.JSON(), nullable=False),
        sa.CheckConstraint("route_type IN ('military','trade','migration','political','historical','custom')", name="ck_geo_routes_type"),
        sa.CheckConstraint("line_style IN ('solid','dashed','dotted')", name="ck_geo_routes_line_style"),
    )
    op.create_index("ix_geo_routes_scene_id", "geo_routes", ["scene_id"])

    op.create_table(
        "geo_layers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scene_id", sa.Integer(), sa.ForeignKey("geo_scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("layer_type", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("visible", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("ordering", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("opacity", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("style_config", sa.JSON(), nullable=False),
        sa.CheckConstraint("layer_type IN ('base','markers','routes','regions','labels','custom')", name="ck_geo_layers_type"),
    )
    op.create_index("ix_geo_layers_scene_id", "geo_layers", ["scene_id"])


def downgrade() -> None:
    op.drop_table("geo_layers")
    op.drop_table("geo_routes")
    op.drop_table("geo_markers")
    op.drop_table("geo_places")
    op.drop_table("geo_scenes")
