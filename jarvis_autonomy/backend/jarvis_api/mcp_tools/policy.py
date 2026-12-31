"""Shared persistent MCP exposure policy."""
from sqlalchemy import text
from sqlalchemy.engine import Engine
from uuid import uuid4

class ExposurePolicy:
    def __init__(self, engine: Engine):
        self.engine = engine

    def initialize_defaults(self, keys: set[str]) -> None:
        """Enable all tools for an unconfigured policy, preserving saved choices."""
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            if conn.execute(text("SELECT 1 FROM mcp_policy LIMIT 1")).first():
                return
            conn.execute(text("INSERT INTO mcp_policy(key, enabled) VALUES(:key, 1)"),
                         [{"key": key} for key in sorted(keys)])

    def enabled(self) -> set[str]:
        with self.engine.connect() as conn:
            return set(conn.execute(text("SELECT key FROM mcp_policy WHERE enabled=1")).scalars())

    def set(self, key: str, enabled: bool, actor_id: str) -> None:
        self.set_many([key], enabled, actor_id)

    def set_many(self, keys: list[str], enabled: bool, actor_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO mcp_policy(key, enabled, updated_by) VALUES(:key,:enabled,:actor) "
                "ON CONFLICT(key) DO UPDATE SET enabled=:enabled, updated_by=:actor"),
                [{"key": key, "enabled": enabled, "actor": actor_id} for key in keys])
            conn.execute(text("INSERT INTO audit_logs(id, actor_user_id, action, resource_type, outcome) "
                "VALUES(:id,:actor,:action,'mcp_policy','accepted')"),
                [{"id": str(uuid4()), "actor": actor_id, "action": f"mcp.{key}.{'enable' if enabled else 'disable'}"} for key in keys])
            conn.execute(text("DELETE FROM audit_logs WHERE id IN (SELECT id FROM audit_logs "
                              "ORDER BY created_at DESC,id DESC LIMIT -1 OFFSET 10000)"))
