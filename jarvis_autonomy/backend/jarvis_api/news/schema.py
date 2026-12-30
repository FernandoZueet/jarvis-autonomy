"""Alembic helpers for the feed and article storage."""
import sqlalchemy as sa


def upgrade(op):
    op.create_table(
        "news_feeds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False, unique=True),
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("mcp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.Column("last_polled_at", sa.BigInteger()),
        sa.Column("next_poll_at", sa.BigInteger()),
        sa.Column("last_error", sa.String(200)),
    )
    op.create_index("ix_news_feed_poll", "news_feeds", ["enabled", "next_poll_at", "id"])
    op.create_table(
        "news_articles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("feed_id", sa.String(36), sa.ForeignKey("news_feeds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("link", sa.String(2048)),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("published_at", sa.BigInteger()),
        sa.Column("discovered_at", sa.BigInteger(), nullable=False),
        sa.Column("read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("favorite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("feed_id", "fingerprint", name="uq_news_article_feed_fingerprint"),
    )
    op.create_index("ix_news_articles_feed_discovered", "news_articles", ["feed_id", "discovered_at", "id"])
    op.create_index("ix_news_articles_discovered", "news_articles", ["discovered_at", "id"])
    # Recent fingerprints prevent expired but still-published articles from reappearing.
    op.create_table(
        "news_seen",
        sa.Column("feed_id", sa.String(36), sa.ForeignKey("news_feeds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("last_seen", sa.BigInteger(), nullable=False),
    )


def downgrade(op):
    op.drop_table("news_seen")
    op.drop_table("news_articles")
    op.drop_table("news_feeds")
