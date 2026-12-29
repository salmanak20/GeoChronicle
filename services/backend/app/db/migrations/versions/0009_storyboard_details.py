"""Store a title and description on storyboards so they can be authored manually."""
from alembic import op
import sqlalchemy as sa

revision = "0009_storyboard_details"
down_revision = "0008_script_section_approval"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable without a default: existing AI-generated storyboards keep their rows unchanged.
    op.add_column("storyboards", sa.Column("title", sa.String(length=200), nullable=True))
    op.add_column("storyboards", sa.Column("description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("storyboards", "description")
    op.drop_column("storyboards", "title")
