"""Persistent aggregate AI dispatch quota; interrupted attempts count."""
import time
from sqlalchemy import text
from .tasks.store import TaskConflict


def reserve_dispatch(store, run_id: str, limit: int, *, now: int | None = None):
    if limit == 0:
        raise TaskConflict("AI dispatch is disabled by administrator")
    now = int(time.time()) if now is None else now
    with store._write() as conn:
        conn.execute(text("DELETE FROM ai_dispatch_usage WHERE started_at<=:cutoff"), {"cutoff": now - 86400})
        used = conn.execute(text("SELECT count(*) FROM ai_dispatch_usage")).scalar_one()
        if used >= limit:
            raise TaskConflict("Rolling 24-hour AI dispatch limit reached")
        conn.execute(text("INSERT INTO ai_dispatch_usage(run_id,started_at) VALUES(:run,:now)"),
                     {"run": run_id, "now": now})
