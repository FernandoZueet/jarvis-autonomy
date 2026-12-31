"""Bounded feed configuration, article persistence and deduplication."""
import os
import time
from datetime import datetime, time as midnight
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from uuid import uuid4

from sqlalchemy import text

from ..tasks.store import TaskConflict, TaskNotFound
from .models import ArticleFlags, FeedInput

MAX_FEEDS = 50
MAX_ARTICLES = 500  # Per-feed hard cap, including favorites.
MAX_SEEN = 3000
MIN_MANUAL_INTERVAL = 60
FEED_FIELDS = ("id", "name", "url", "interval_minutes", "retention_days", "enabled", "mcp_enabled", "daily_cleanup", "daily_cleanup_timezone",
               "created_at", "updated_at", "last_polled_at", "next_poll_at", "last_error")
ARTICLE_FIELDS = ("id", "feed_id", "title", "link", "summary", "published_at", "discovered_at", "read", "favorite")
ARTICLE_SELECT = ",".join(f"a.{field}" for field in ARTICLE_FIELDS) + ", f.name AS feed_name"


def _feed_dict(row, *, mcp_only=False):
    result = {key: row[key] for key in FEED_FIELDS}
    result["enabled"] = bool(result["enabled"])
    result["mcp_enabled"] = bool(result["mcp_enabled"])
    result["daily_cleanup"] = bool(result["daily_cleanup"])
    if mcp_only:
        result.pop("url")
    return result


def daily_cutoff(now: int, timezone: str | None) -> int:
    """Start of today's local collection day; compare UTC epoch timestamps."""
    try:
        zone = ZoneInfo(timezone or os.environ.get("TZ") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    date = datetime.fromtimestamp(now, zone).date()
    return int(datetime.combine(date, midnight.min, tzinfo=zone).timestamp())


def _article_dict(row):
    return {**dict(row), "read": bool(row["read"]), "favorite": bool(row["favorite"])}


class NewsStore:
    def __init__(self, task_store):
        self._store = task_store

    def _get(self, conn, feed_id):
        row = conn.execute(text("SELECT * FROM news_feeds WHERE id=:id"), {"id": feed_id}).mappings().first()
        if row is None:
            raise TaskNotFound("Feed not found")
        return row

    def list_feeds(self, *, mcp_only=False):
        sql = "SELECT * FROM news_feeds" + (" WHERE mcp_enabled=1" if mcp_only else "")
        with self._store.engine.connect() as conn:
            return [_feed_dict(row, mcp_only=mcp_only) for row in conn.execute(text(sql + " ORDER BY name COLLATE NOCASE,id")).mappings()]

    def get_feed(self, feed_id):
        with self._store.engine.connect() as conn:
            return _feed_dict(self._get(conn, feed_id))

    def _create_feed(self, conn, data: FeedInput, actor):
        now, key = int(time.time()), str(uuid4())
        conn.execute(text("INSERT INTO news_feeds(id,name,url,interval_minutes,retention_days,daily_cleanup,daily_cleanup_timezone,enabled,mcp_enabled,owner_id,created_at,updated_at,next_poll_at) "
                          "VALUES(:id,:name,:url,:interval_minutes,:retention_days,:daily_cleanup,:daily_cleanup_timezone,:enabled,:mcp_enabled,:actor,:now,:now,:next)"),
                     {**data.model_dump(), "id": key, "actor": actor, "now": now, "next": now if data.enabled else None})
        self._store._audit(conn, actor, "news.feed.create", key, "news_feed")
        return _feed_dict(self._get(conn, key))

    def create_feed(self, data: FeedInput, actor):
        with self._store._write() as conn:
            if conn.execute(text("SELECT COUNT(*) FROM news_feeds")).scalar_one() >= MAX_FEEDS:
                raise TaskConflict("Feed limit reached")
            if conn.execute(text("SELECT 1 FROM news_feeds WHERE url=:url"), {"url": data.url}).first():
                raise TaskConflict("Feed URL already registered")
            return self._create_feed(conn, data, actor)

    def import_feeds(self, feeds, actor, skipped=0):
        with self._store._write() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM news_feeds")).scalar_one()
            existing = set(conn.execute(text("SELECT url FROM news_feeds")).scalars())
            imported = 0
            for feed in feeds:
                if feed.url in existing or count >= MAX_FEEDS:
                    skipped += 1
                    continue
                # Enforce no-fetch and no-sharing regardless of caller settings.
                feed = feed.model_copy(update={"enabled": False, "mcp_enabled": False})
                self._create_feed(conn, feed, actor)
                existing.add(feed.url)
                imported += 1
                count += 1
            return {"imported": imported, "skipped": skipped}

    def update_feed(self, feed_id, data: FeedInput, actor):
        with self._store._write() as conn:
            current = self._get(conn, feed_id)
            if conn.execute(text("SELECT 1 FROM news_feeds WHERE url=:url AND id!=:id"), {"id": feed_id, "url": data.url}).first():
                raise TaskConflict("Feed URL already registered")
            now = int(time.time())
            next_at = None
            if data.enabled:
                if not current["enabled"] or current["url"] != data.url or current["interval_minutes"] != data.interval_minutes:
                    next_at = now
                else:
                    next_at = current["next_poll_at"]
            conn.execute(text("UPDATE news_feeds SET name=:name,url=:url,interval_minutes=:interval_minutes,retention_days=:retention_days,"
                              "daily_cleanup=:daily_cleanup,daily_cleanup_timezone=:daily_cleanup_timezone,enabled=:enabled,mcp_enabled=:mcp_enabled,revision=revision+1,updated_at=:now,next_poll_at=:next,"
                              "last_error=CASE WHEN url!=:url THEN NULL ELSE last_error END WHERE id=:id"),
                         {**data.model_dump(), "id": feed_id, "now": now, "next": next_at})
            # A different source is a new logical feed; do not leak old articles
            # into a newly shared source or keep an obsolete deduplication cache.
            if current["url"] != data.url:
                conn.execute(text("DELETE FROM news_articles WHERE feed_id=:id"), {"id": feed_id})
                conn.execute(text("DELETE FROM news_seen WHERE feed_id=:id"), {"id": feed_id})
                conn.execute(text("UPDATE news_feeds SET last_polled_at=NULL WHERE id=:id"), {"id": feed_id})
            self._prune(conn, feed_id, data.retention_days, now)
            if data.daily_cleanup:
                self._prune_daily(conn, feed_id, now, data.daily_cleanup_timezone)
            self._store._audit(conn, actor, "news.feed.update", feed_id, "news_feed")
            return _feed_dict(self._get(conn, feed_id))

    def delete_feed(self, feed_id, actor):
        with self._store._write() as conn:
            self._get(conn, feed_id)
            conn.execute(text("DELETE FROM news_feeds WHERE id=:id"), {"id": feed_id})
            self._store._audit(conn, actor, "news.feed.delete", feed_id, "news_feed")

    def queue_refresh(self, feed_id, actor):
        with self._store._write() as conn:
            current = self._get(conn, feed_id)
            if not current["enabled"]:
                raise TaskConflict("Enable this feed before refreshing it")
            now = int(time.time())
            if current["last_polled_at"] is not None and now - current["last_polled_at"] < MIN_MANUAL_INTERVAL:
                raise TaskConflict("Wait one minute between feed refreshes")
            conn.execute(text("UPDATE news_feeds SET next_poll_at=:now WHERE id=:id"), {"id": feed_id, "now": now})
            self._store._audit(conn, actor, "news.feed.refresh", feed_id, "news_feed")
            return _feed_dict(self._get(conn, feed_id))

    def due(self):
        with self._store.engine.connect() as conn:
            row = conn.execute(text("SELECT * FROM news_feeds WHERE enabled=1 AND next_poll_at<=:now "
                                    "ORDER BY next_poll_at,id LIMIT 1"), {"now": int(time.time())}).mappings().first()
            return dict(row) if row else None

    def _prune(self, conn, feed_id, days, now):
        args = {"id": feed_id, "cutoff": now - days * 86400, "limit": MAX_ARTICLES, "seen": MAX_SEEN}
        conn.execute(text("DELETE FROM news_articles WHERE feed_id=:id AND favorite=0 AND discovered_at<:cutoff"), args)
        conn.execute(text("DELETE FROM news_articles WHERE feed_id=:id AND id NOT IN "
                          "(SELECT id FROM news_articles WHERE feed_id=:id ORDER BY favorite DESC,discovered_at DESC,id DESC LIMIT :limit)"), args)
        conn.execute(text("DELETE FROM news_seen WHERE feed_id=:id AND fingerprint NOT IN "
                          "(SELECT fingerprint FROM news_seen WHERE feed_id=:id ORDER BY last_seen DESC,fingerprint DESC LIMIT :seen)"), args)

    @staticmethod
    def _prune_daily(conn, feed_id, now, timezone):
        conn.execute(text("DELETE FROM news_articles WHERE feed_id=:id AND favorite=0 AND discovered_at<:cutoff"),
                     {"id": feed_id, "cutoff": daily_cutoff(now, timezone)})

    def prune_daily(self):
        # Check enabled cleanup policies even if the feed is disabled, without network access.
        with self._store._write() as conn:
            now = int(time.time())
            for feed in conn.execute(text("SELECT id,daily_cleanup_timezone FROM news_feeds WHERE daily_cleanup=1")).mappings():
                self._prune_daily(conn, feed["id"], now, feed["daily_cleanup_timezone"])

    def prune_all(self):
        with self._store._write() as conn:
            now = int(time.time())
            for feed in conn.execute(text("SELECT id,retention_days FROM news_feeds")).mappings().all():
                self._prune(conn, feed["id"], feed["retention_days"], now)

    def finish_poll(self, snapshot, entries=None, error=None):
        """Reject stale snapshots after feed settings changes/deletion."""
        with self._store._write() as conn:
            feed_id = snapshot["id"]
            try:
                current = self._get(conn, feed_id)
            except TaskNotFound:
                return
            if not current["enabled"] or current["revision"] != snapshot["revision"]:
                return
            now = int(time.time())
            if entries is not None:
                for entry in entries:
                    params = {**entry, "feed_id": feed_id, "now": now, "id": str(uuid4())}
                    seen = conn.execute(text("SELECT 1 FROM news_seen WHERE feed_id=:feed_id AND fingerprint=:fingerprint"), params).first()
                    if seen:
                        conn.execute(text("UPDATE news_seen SET last_seen=:now WHERE feed_id=:feed_id AND fingerprint=:fingerprint"), params)
                        # Do not reinsert articles expired or trimmed by retention.
                        conn.execute(text("UPDATE news_articles SET title=:title,link=:link,summary=:summary,published_at=:published_at "
                                          "WHERE feed_id=:feed_id AND fingerprint=:fingerprint"), params)
                    else:
                        conn.execute(text("INSERT INTO news_seen(feed_id,fingerprint,last_seen) VALUES(:feed_id,:fingerprint,:now)"), params)
                        conn.execute(text("INSERT INTO news_articles(id,feed_id,fingerprint,title,link,summary,published_at,discovered_at) "
                                          "VALUES(:id,:feed_id,:fingerprint,:title,:link,:summary,:published_at,:now) "
                                          "ON CONFLICT(feed_id,fingerprint) DO UPDATE SET title=excluded.title,link=excluded.link,"
                                          "summary=excluded.summary,published_at=excluded.published_at"), params)
            conn.execute(text("UPDATE news_feeds SET last_polled_at=:now,next_poll_at=:next,last_error=:error WHERE id=:id"),
                         {"id": feed_id, "now": now, "next": now + current["interval_minutes"] * 60, "error": error})
            self._prune(conn, feed_id, current["retention_days"], now)
            if current["daily_cleanup"]:
                self._prune_daily(conn, feed_id, now, current["daily_cleanup_timezone"])

    @staticmethod
    def _get_article(conn, article_id, *, mcp_only=False):
        sql = f"SELECT {ARTICLE_SELECT} FROM news_articles a JOIN news_feeds f ON f.id=a.feed_id WHERE a.id=:id"
        if mcp_only:
            sql += " AND f.mcp_enabled=1"
        row = conn.execute(text(sql), {"id": article_id}).mappings().first()
        if row is None:
            raise TaskNotFound("Article not found")
        return _article_dict(row)

    def get_article(self, article_id, *, mcp_only=False):
        with self._store.engine.connect() as conn:
            return self._get_article(conn, article_id, mcp_only=mcp_only)

    def list_articles(self, *, query="", feed_id=None, unread=False, favorites=False, limit=20, offset=0, mcp_only=False, sort_by="discovered_at", direction="desc"):
        if not 1 <= limit <= 100 or not 0 <= offset <= 25000 or len(query) > 200:
            raise ValueError("Invalid pagination or search")
        sql = f"SELECT {ARTICLE_SELECT} FROM news_articles a JOIN news_feeds f ON f.id=a.feed_id WHERE 1=1"
        params = {"limit": limit, "offset": offset}
        if mcp_only:
            sql += " AND f.mcp_enabled=1"
        if feed_id:
            sql += " AND a.feed_id=:feed_id"
            params["feed_id"] = feed_id
        if unread:
            sql += " AND a.read=0"
        if favorites:
            sql += " AND a.favorite=1"
        if query.strip():
            # LIKE wildcard characters in the query are treated literally.
            params["query"] = "%" + query.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
            sql += " AND (a.title LIKE :query ESCAPE '!' OR a.summary LIKE :query ESCAPE '!')"
        columns = {"discovered_at": "a.discovered_at", "published_at": "COALESCE(a.published_at,a.discovered_at)",
                   "title": "a.title COLLATE NOCASE", "feed_name": "f.name COLLATE NOCASE",
                   "read": "a.read", "favorite": "a.favorite"}
        if sort_by not in columns or direction not in ("asc", "desc"):
            raise ValueError("Invalid sort")
        sql += f" ORDER BY {columns[sort_by]} {direction.upper()},a.id DESC LIMIT :limit OFFSET :offset"
        with self._store.engine.connect() as conn:
            return [_article_dict(row) for row in conn.execute(text(sql), params).mappings()]

    def update_article(self, article_id, data: ArticleFlags, actor):
        with self._store._write() as conn:
            self._get_article(conn, article_id)
            values = data.model_dump(exclude_none=True)
            # Fixed validated field names, never concatenate user-provided SQL.
            assignments = ",".join(f"{key}=:{key}" for key in ("read", "favorite") if key in values)
            conn.execute(text(f"UPDATE news_articles SET {assignments} WHERE id=:id"), {**values, "id": article_id})
            self._store._audit(conn, actor, "news.article.update", article_id, "news_article")
            return self._get_article(conn, article_id)


    def mark_article_read(self, article_id, actor, *, mcp_only=False):
        """Explicit idempotent action. Authorization and mutation are atomic."""
        with self._store._write() as conn:
            article = self._get_article(conn, article_id, mcp_only=mcp_only)
            if not article["read"]:
                conn.execute(text("UPDATE news_articles SET read=1 WHERE id=:id"), {"id": article_id})
                self._store._audit(conn, actor, "news.article.mark_read", article_id, "news_article")
            return self._get_article(conn, article_id, mcp_only=mcp_only)

    def delete_article(self, article_id, actor):
        with self._store._write() as conn:
            article = self._get_article(conn, article_id)
            # Preserve/refresh the bounded fingerprint tombstone even for a long-lived favorite.
            conn.execute(text("INSERT INTO news_seen(feed_id,fingerprint,last_seen) "
                              "SELECT feed_id,fingerprint,:now FROM news_articles WHERE id=:id "
                              "ON CONFLICT(feed_id,fingerprint) DO UPDATE SET last_seen=excluded.last_seen"),
                         {"id": article_id, "now": int(time.time())})
            conn.execute(text("DELETE FROM news_articles WHERE id=:id"), {"id": article_id})
            conn.execute(text("DELETE FROM news_seen WHERE feed_id=:id AND fingerprint NOT IN "
                              "(SELECT fingerprint FROM news_seen WHERE feed_id=:id ORDER BY last_seen DESC,fingerprint DESC LIMIT :seen)"),
                         {"id": article["feed_id"], "seen": MAX_SEEN})
            self._store._audit(conn, actor, "news.article.delete", article_id, "news_article")
