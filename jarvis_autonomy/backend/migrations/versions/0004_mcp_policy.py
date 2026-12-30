"""Persist module and individual tool exposure, disabled by default."""
from alembic import op
import sqlalchemy as sa

revision = "0004_mcp_policy"
down_revision = "0003_task_scheduler"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("mcp_policy",
        sa.Column("key", sa.String(120), primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )


def downgrade():
    op.drop_table("mcp_policy")
