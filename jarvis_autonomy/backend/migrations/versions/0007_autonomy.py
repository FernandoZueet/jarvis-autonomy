"""Add independent memory and news storage domains."""
from alembic import op
import sqlalchemy as sa
from jarvis_api.memory.schema import upgrade as upgrade_memory, downgrade as downgrade_memory
from jarvis_api.news.schema import upgrade as upgrade_news, downgrade as downgrade_news
from jarvis_api.prompts.schema import upgrade as upgrade_prompt_defaults, downgrade as downgrade_prompt_defaults

revision = "0007_autonomy"
down_revision = "0006_prompts"
branch_labels = None
depends_on = None


def upgrade():
    upgrade_prompt_defaults()
    upgrade_memory()
    upgrade_news(op)
    op.create_table("ai_dispatch_usage",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("started_at", sa.BigInteger, nullable=False))
    op.create_index("ix_ai_dispatch_usage_time", "ai_dispatch_usage", ["started_at"])


def downgrade():
    op.drop_table("ai_dispatch_usage")
    downgrade_news(op)
    downgrade_memory()
    downgrade_prompt_defaults()
