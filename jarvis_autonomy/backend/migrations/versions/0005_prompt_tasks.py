"""Retire script tasks without deleting history; retain bounded AI responses."""
from alembic import op
import sqlalchemy as sa

revision = "0005_prompt_tasks"
down_revision = "0004_mcp_policy"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("task_runs", sa.Column("output", sa.Text(), nullable=True))
    op.execute(sa.text("UPDATE tasks SET enabled=0,next_run=NULL WHERE json_extract(definition,'$.handler')='ha.script'"))


def downgrade():
    op.drop_column("task_runs", "output")
