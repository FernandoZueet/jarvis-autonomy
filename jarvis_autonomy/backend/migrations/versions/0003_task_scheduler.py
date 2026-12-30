"""Add durable task schedules and bounded execution history."""
from alembic import op
import sqlalchemy as sa

revision = "0003_task_scheduler"
down_revision = "0002_installation_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("definition", sa.JSON, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("next_run", sa.BigInteger),
        sa.Column("created_at", sa.BigInteger, nullable=False),
        sa.Column("updated_at", sa.BigInteger, nullable=False),
    )
    op.create_index("ix_tasks_due", "tasks", ["enabled", "next_run", "id"])
    op.create_table(
        "task_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scheduled_at", sa.BigInteger),
        sa.Column("started_at", sa.BigInteger, nullable=False),
        sa.Column("finished_at", sa.BigInteger),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("detail", sa.String(80)),
        sa.CheckConstraint("status IN ('running','succeeded','failed','skipped','interrupted','timed_out')"),
        sa.UniqueConstraint("task_id", "scheduled_at", name="uq_task_occurrence"),
    )
    op.create_index("ix_task_runs_history", "task_runs", ["task_id", "started_at", "id"])
    op.create_index("ix_task_runs_running", "task_runs", ["task_id"], unique=True,
                    sqlite_where=sa.text("status = 'running'"))


def downgrade() -> None:
    op.drop_table("task_runs")
    op.drop_table("tasks")
