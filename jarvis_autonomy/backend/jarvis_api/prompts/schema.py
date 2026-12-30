"""Add managed JSON defaults to existing saved prompts and revisions."""
from alembic import op
import sqlalchemy as sa


def upgrade():
    for table in ("prompts", "prompt_revisions"):
        op.add_column(table, sa.Column("default_variables", sa.Text(), nullable=False, server_default="{}"))


def downgrade():
    for table in ("prompt_revisions", "prompts"):
        op.drop_column(table, "default_variables")
