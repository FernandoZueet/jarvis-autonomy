"""SQLite memory repository. All filters and MCP access checks are server-side."""
import json
import re
import time
from uuid import uuid4

from sqlalchemy import text

from ..tasks.store import TaskConflict, TaskNotFound
from .models import MAX_MEMORIES, MAX_PAGE_SIZE, Memory, MemoryInput, UpdateMemory


class MemoryStore:
    def __init__(self, task_store):
        self.store = task_store

    @staticmethod
    def _model(row):
        return Memory.model_validate({**dict(row), "tags": json.loads(row["tags"]),
                                      "mcp_enabled": bool(row["mcp_enabled"])})

    @staticmethod
    def _not_expired(expires_at, now):
        if expires_at is not None and expires_at <= now:
            raise TaskConflict("Expiration must be in the future")

    def _get(self, conn, memory_id, now, *, mcp_actor=None, write=False):
        row = conn.execute(text("SELECT * FROM memories WHERE id=:id AND (expires_at IS NULL OR expires_at>:now)"),
                           {"id": memory_id, "now": now}).mappings().first()
        if row is None:
            raise TaskNotFound("Memory not found")
        if mcp_actor is not None and (not row["mcp_enabled"] or
                                    (write and (row["owner_id"] != mcp_actor or row["origin"] != "mcp"))):
            # Do not disclose private records or grant writes to shared human data.
            raise TaskNotFound("Memory not found")
        return self._model(row)

    def get(self, memory_id, *, mcp_actor=None):
        with self.store.engine.connect() as conn:
            return self._get(conn, memory_id, int(time.time()), mcp_actor=mcp_actor)

    def list(self, *, query="", category=None, tag=None, limit=20, offset=0, mcp_actor=None):
        if not 1 <= limit <= MAX_PAGE_SIZE or not 0 <= offset <= MAX_MEMORIES:
            raise ValueError("Invalid pagination")
        if len(query) > 200 or (category is not None and len(category) > 64) or (tag is not None and len(tag) > 32):
            raise ValueError("Invalid filter")
        where = ["(m.expires_at IS NULL OR m.expires_at>:now)"]
        params = {"now": int(time.time()), "limit": limit, "offset": offset}
        if mcp_actor is not None:
            where.append("m.mcp_enabled=1")
        if category:
            where.append("m.category=:category")
            params["category"] = category.strip().casefold()
        if tag:
            where.append("EXISTS(SELECT 1 FROM json_each(m.tags) WHERE value=:tag)")
            params["tag"] = tag.strip().casefold()
        source = "memories m"
        order = "m.updated_at DESC,m.id"
        if query.strip():
            # Search literal words, not FTS control syntax, with bounded token count.
            terms = re.findall(r"[^\W_]+", query, flags=re.UNICODE)[:12]
            if not terms:
                return []
            source += " JOIN memories_fts ON memories_fts.rowid=m.rowid"
            where.append("memories_fts MATCH :search")
            params["search"] = " AND ".join('"' + word + '"' for word in terms)
            order = "bm25(memories_fts),m.updated_at DESC,m.id"
        sql = f"SELECT m.* FROM {source} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT :limit OFFSET :offset"
        with self.store.engine.connect() as conn:
            return [self._model(row) for row in conn.execute(text(sql), params).mappings()]

    def create(self, data: MemoryInput, actor, *, mcp=False):
        now = int(time.time())
        self._not_expired(data.expires_at, now)
        memory_id = str(uuid4())
        with self.store._write() as conn:
            # Purge only the expired records; no polling worker needed.
            conn.execute(text("DELETE FROM memories WHERE expires_at IS NOT NULL AND expires_at<=:now"), {"now": now})
            if conn.execute(text("SELECT COUNT(*) FROM memories")).scalar_one() >= MAX_MEMORIES:
                raise TaskConflict("Memory limit reached")
            params = {**data.model_dump(), "id": memory_id, "actor": actor, "now": now,
                      "tags": json.dumps(data.tags, ensure_ascii=False),
                      "origin": "mcp" if mcp else "human",
                      "mcp_enabled": True if mcp else data.mcp_enabled}
            conn.execute(text(
                "INSERT INTO memories(id,title,content,category,tags,expires_at,mcp_enabled,origin,owner_id,created_by,updated_by,created_at,updated_at)"
                " VALUES(:id,:title,:content,:category,:tags,:expires_at,:mcp_enabled,:origin,:actor,:actor,:actor,:now,:now)"), params)
            self.store._audit(conn, actor, "memory.create", memory_id, "memory")
            return self._get(conn, memory_id, now)

    def update(self, memory_id, data: UpdateMemory, actor, *, mcp=False):
        now = int(time.time())
        self._not_expired(data.expires_at, now)
        with self.store._write() as conn:
            current = self._get(conn, memory_id, now, mcp_actor=actor if mcp else None, write=True)
            if current.revision != data.revision:
                raise TaskConflict("Memory has changed; reload before saving")
            params = {**data.model_dump(), "id": memory_id, "actor": actor, "now": now,
                      "tags": json.dumps(data.tags, ensure_ascii=False),
                      "mcp_enabled": current.mcp_enabled if mcp else data.mcp_enabled}
            conn.execute(text(
                "UPDATE memories SET title=:title,content=:content,category=:category,tags=:tags,expires_at=:expires_at,"
                "mcp_enabled=:mcp_enabled,updated_by=:actor,updated_at=:now,revision=revision+1 WHERE id=:id"), params)
            self.store._audit(conn, actor, "memory.update", memory_id, "memory")
            return self._get(conn, memory_id, now)

    def delete(self, memory_id, actor, *, mcp=False):
        with self.store._write() as conn:
            self._get(conn, memory_id, int(time.time()), mcp_actor=actor if mcp else None, write=True)
            conn.execute(text("DELETE FROM memories WHERE id=:id"), {"id": memory_id})
            self.store._audit(conn, actor, "memory.delete", memory_id, "memory")
