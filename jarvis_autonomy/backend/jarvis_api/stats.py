"""Bounded aggregate queries for Home Assistant entities and the dashboard."""
import time
from sqlalchemy import text


def collect_stats(engine):
    now = int(time.time())
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT
              (SELECT count(*) FROM tasks WHERE enabled=1) AS active_tasks,
              (SELECT min(next_run) FROM tasks WHERE enabled=1) AS next_execution,
              (SELECT count(DISTINCT task_id) FROM task_runs
                 WHERE status IN ('failed','timed_out','interrupted') AND started_at>=:recent) AS failed_tasks,
              (SELECT count(*) FROM memories WHERE expires_at IS NULL OR expires_at>:now) AS memory_count,
              (SELECT count(*) FROM news_articles WHERE read=0) AS unread_news,
              (SELECT count(*) FROM news_feeds WHERE enabled=1) AS active_feeds,
              (SELECT count(*) FROM prompts) AS prompt_count
        """), {"recent": now - 86400, "now": now}).mappings().one()
        return dict(row)
