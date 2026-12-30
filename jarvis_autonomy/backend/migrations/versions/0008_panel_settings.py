"""Persist the single installation's operational settings."""
from alembic import op
import sqlalchemy as sa

revision = "0008_panel_settings"
down_revision = "0007_autonomy"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("panel_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("settings", sa.Text(), nullable=False),
        sa.CheckConstraint("id = 1 AND revision >= 1", name="single_panel_settings"))

    op.create_table("runtime_policy",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mcp_allow_prompts", sa.Boolean(), nullable=False),
        sa.Column("daily_ai_limit", sa.Integer(), nullable=False),
        sa.CheckConstraint("id=1 AND daily_ai_limit BETWEEN 0 AND 1000", name="single_runtime_policy"))


def downgrade():
    op.drop_table("runtime_policy")
    op.drop_table("panel_settings")
