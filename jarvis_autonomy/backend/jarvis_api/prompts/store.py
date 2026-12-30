"""Bounded prompt repository; slugs are stable references."""
import time
import hashlib
import json

from sqlalchemy import text
from ..tasks.store import TaskConflict, TaskNotFound
from .models import CreatePrompt, UpdatePrompt, Prompt, PromptRevision, RenderInput, Variables

MAX_PROMPTS = 100
MAX_REVISIONS = 20


class PromptStore:
    def __init__(self, task_store):
        self.store = task_store

    def _get(self, conn, slug):
        row = conn.execute(text("SELECT * FROM prompts WHERE slug=:slug"), {"slug": slug}).mappings().first()
        if row is None:
            raise TaskNotFound("Prompt not found")
        return Prompt.model_validate({**{key: row[key] for key in Prompt.model_fields}, "mcp_enabled": bool(row["mcp_enabled"])})

    def get(self, slug):
        with self.store.engine.connect() as conn:
            return self._get(conn, slug)

    def render_input(self, slug, overrides=None, *, mcp_only=False) -> RenderInput:
        """Resolve one saved snapshot; caller data is the only variable source."""
        prompt = self.get(slug)
        if mcp_only and not prompt.mcp_enabled:
            raise TaskConflict("Prompt is not shared with MCP")
        caller = Variables(variables=overrides if overrides is not None else {}).variables
        return RenderInput(template=prompt.template, variables=caller)

    def list(self, *, mcp_only=False):
        sql = "SELECT slug,name,description,revision,mcp_enabled,created_at,updated_at FROM prompts"
        if mcp_only:
            sql += " WHERE mcp_enabled=1"
        with self.store.engine.connect() as conn:
            return [{**dict(row), "mcp_enabled": bool(row["mcp_enabled"])} for row in conn.execute(text(sql + " ORDER BY name COLLATE NOCASE,slug LIMIT 100")).mappings()]

    def entity_snapshot(self, previous: str | None = None):
        """Return all current prompts in a single consistent authenticated snapshot."""
        with self.store.engine.connect() as conn:
            prompts = [{**{key: row[key] for key in Prompt.model_fields},
                        "mcp_enabled": bool(row["mcp_enabled"])}
                       for row in conn.execute(text("SELECT * FROM prompts ORDER BY slug LIMIT 100")).mappings()]
        revision = hashlib.sha256(json.dumps(prompts, sort_keys=True, separators=(",", ":"),
                                             ensure_ascii=False).encode()).hexdigest()
        return {"revision": revision, "prompts": None if revision == previous else prompts}

    def _snapshot(self, conn, slug, actor):
        conn.execute(text("INSERT INTO prompt_revisions(slug,revision,name,description,template,created_at,created_by) "
                          "SELECT slug,revision,name,description,template,updated_at,:actor FROM prompts WHERE slug=:slug"),
                     {"slug": slug, "actor": actor})
        conn.execute(text("DELETE FROM prompt_revisions WHERE slug=:slug AND revision NOT IN "
                          "(SELECT revision FROM prompt_revisions WHERE slug=:slug ORDER BY revision DESC LIMIT 20)"),
                     {"slug": slug})

    def create(self, data: CreatePrompt, actor):
        with self.store._write() as conn:
            if conn.execute(text("SELECT COUNT(*) FROM prompts")).scalar_one() >= MAX_PROMPTS:
                raise TaskConflict("Prompt limit reached")
            if conn.execute(text("SELECT 1 FROM prompts WHERE slug=:slug"), {"slug": data.slug}).first():
                raise TaskConflict("Prompt slug already exists")
            now = int(time.time())
            conn.execute(text("INSERT INTO prompts(slug,name,description,template,mcp_enabled,owner_id,created_by,updated_by,created_at,updated_at) "
                              "VALUES(:slug,:name,:description,:template,:mcp_enabled,:actor,:actor,:actor,:now,:now)"),
                         {**data.model_dump(),
                          "actor": actor, "now": now})
            self._snapshot(conn, data.slug, actor)
            self.store._audit(conn, actor, "prompt.create", data.slug, "prompt")
            return self._get(conn, data.slug)

    def update(self, slug, data: UpdatePrompt, actor):
        with self.store._write() as conn:
            current = self._get(conn, slug)
            if current.revision != data.revision:
                raise TaskConflict("Prompt has changed; reload it before saving")
            conn.execute(text("UPDATE prompts SET name=:name,description=:description,template=:template,mcp_enabled=:mcp_enabled,"
                              "revision=revision+1,updated_at=:now,updated_by=:actor WHERE slug=:slug"),
                         {**data.model_dump(),
                          "slug": slug, "now": int(time.time()), "actor": actor})
            self._snapshot(conn, slug, actor)
            self.store._audit(conn, actor, "prompt.update", slug, "prompt")
            return self._get(conn, slug)

    def revisions(self, slug):
        with self.store.engine.connect() as conn:
            self._get(conn, slug)
            return [PromptRevision.model_validate({key: row[key] for key in PromptRevision.model_fields}) for row in conn.execute(text(
                "SELECT * FROM prompt_revisions WHERE slug=:slug ORDER BY revision DESC LIMIT 20"), {"slug": slug}).mappings()]

    def delete(self, slug, actor):
        with self.store._write() as conn:
            self._get(conn, slug)
            if conn.execute(text("SELECT 1 FROM tasks WHERE json_extract(definition,'$.payload.prompt_slug')=:slug LIMIT 1"),
                            {"slug": slug}).first():
                raise TaskConflict("Prompt is used by a task; remove the reference first")
            conn.execute(text("DELETE FROM prompts WHERE slug=:slug"), {"slug": slug})
            self.store._audit(conn, actor, "prompt.delete", slug, "prompt")
