"""Memory migration component (called by the application migration)."""
from alembic import op
import sqlalchemy as sa


def upgrade():
    op.create_table(
        "memories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False, server_default=""),
        sa.Column("tags", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("expires_at", sa.BigInteger()),
        sa.Column("mcp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("origin", sa.String(8), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_memories_expiry", "memories", ["expires_at"])
    op.create_index("ix_memories_category", "memories", ["category", "updated_at"])
    op.create_index("ix_memories_owner", "memories", ["owner_id", "mcp_enabled"])
    # SQLite FTS5 external-content index: no duplicate document text.
    op.execute("CREATE VIRTUAL TABLE memories_fts USING fts5(title,content,category,tags,content='memories',content_rowid='rowid')")
    op.execute("""CREATE TRIGGER memories_fts_insert AFTER INSERT ON memories BEGIN
        INSERT INTO memories_fts(rowid,title,content,category,tags) VALUES(new.rowid,new.title,new.content,new.category,new.tags);
    END""")
    op.execute("""CREATE TRIGGER memories_fts_delete AFTER DELETE ON memories BEGIN
        INSERT INTO memories_fts(memories_fts,rowid,title,content,category,tags) VALUES('delete',old.rowid,old.title,old.content,old.category,old.tags);
    END""")
    op.execute("""CREATE TRIGGER memories_fts_update AFTER UPDATE ON memories BEGIN
        INSERT INTO memories_fts(memories_fts,rowid,title,content,category,tags) VALUES('delete',old.rowid,old.title,old.content,old.category,old.tags);
        INSERT INTO memories_fts(rowid,title,content,category,tags) VALUES(new.rowid,new.title,new.content,new.category,new.tags);
    END""")


def downgrade():
    for name in ("insert", "delete", "update"):
        op.execute(f"DROP TRIGGER memories_fts_{name}")
    op.execute("DROP TABLE memories_fts")
    op.drop_table("memories")
