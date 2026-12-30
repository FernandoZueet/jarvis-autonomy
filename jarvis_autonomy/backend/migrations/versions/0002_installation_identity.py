"""Persist a unique installation identity for the Home Assistant adapter."""
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "0002_installation_identity"
down_revision = "0001_identity_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    installation = op.create_table(
        "installation",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("instance_id", sa.String(36), nullable=False, unique=True),
        sa.CheckConstraint("id = 1", name="single_installation"),
    )
    op.bulk_insert(installation, [{"id": 1, "instance_id": str(uuid4())}])


def downgrade() -> None:
    op.drop_table("installation")
