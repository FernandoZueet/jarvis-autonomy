"""Add opt-in daily news cleanup with an optional IANA timezone override."""
from alembic import op
import sqlalchemy as sa

revision = "0009_news_daily_cleanup"
down_revision = "0008_panel_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("news_feeds", sa.Column("daily_cleanup", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("news_feeds", sa.Column("daily_cleanup_timezone", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("news_feeds", "daily_cleanup_timezone")
    op.drop_column("news_feeds", "daily_cleanup")
