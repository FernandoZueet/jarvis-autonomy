"""SQLite repository. Claims and schedule advancement are one transaction."""
from __future__ import annotations
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import MetaData, Table, select, update, delete, insert, func, text, or_
from sqlalchemy.engine import Engine

from .models import Interval, Run, Task, TaskDefinition, StateEvent, StateTrigger, retired_ai_task, RETIRED_AI_TASK_ERROR

HISTORY_LIMIT = 100
MAX_TASKS = 1000
MISFIRE_GRACE = 60
MAX_CATCHUP_AGE = 86_400


class TaskNotFound(LookupError):
    pass


class TaskConflict(ValueError):
    pass


class TaskStore:
    def __init__(self, engine: Engine):
        self.engine = engine
        metadata = MetaData()
        self.tasks = Table("tasks", metadata, autoload_with=engine)
        self.runs = Table("task_runs", metadata, autoload_with=engine)
        self.audit = Table("audit_logs", metadata, autoload_with=engine)

    @contextmanager
    def _write(self):
        with self.engine.connect() as conn:
            # Serialize writers before reading the current occurrence.
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    def _audit(self, conn, actor_id: str | None, action: str, task_id: str, resource_type: str = "task") -> None:
        if actor_id is None:
            return
        conn.execute(insert(self.audit).values(
            id=str(uuid4()), actor_user_id=actor_id, action=action,
            resource_type=resource_type, resource_id=task_id, outcome="accepted"))
        old = select(self.audit.c.id).order_by(
            self.audit.c.created_at.desc(), self.audit.c.id.desc()).offset(10_000)
        conn.execute(delete(self.audit).where(self.audit.c.id.in_(old)))

    def _get(self, conn, task_id: str) -> Task:
        row = conn.execute(select(self.tasks).where(self.tasks.c.id == task_id)).mappings().first()
        if row is None:
            raise TaskNotFound(task_id)
        return Task.model_validate(dict(row))

    def get(self, task_id: str) -> Task:
        with self.engine.connect() as conn:
            return self._get(conn, task_id)

    def list(self, *, limit: int = 100, offset: int = 0, owner_id: str | None = None, search: str = "", enabled: bool | None = None, after: int | None = None, before: int | None = None, sort_next: bool = False, sort_by: str | None = None, direction: str = "asc") -> list[Task]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("Invalid pagination")
        with self.engine.connect() as conn:
            query = select(self.tasks)
            if owner_id is not None:
                query = query.where(self.tasks.c.owner_id == owner_id)
            if search:
                query = query.where(or_(
                    func.lower(func.json_extract(self.tasks.c.definition, "$.name")).contains(search.lower(), autoescape=True),
                    func.lower(func.coalesce(func.json_extract(self.tasks.c.definition, "$.payload.prompt"), "")).contains(search.lower(), autoescape=True)))
            if enabled is not None:
                query = query.where(self.tasks.c.enabled.is_(enabled))
            if after is not None:
                query = query.where(self.tasks.c.next_run >= after)
            if before is not None:
                query = query.where(self.tasks.c.next_run < before)
            columns = {"name": func.lower(func.json_extract(self.tasks.c.definition, "$.name")),
                       "enabled": self.tasks.c.enabled, "next_run": self.tasks.c.next_run}
            if sort_by is not None:
                if sort_by not in columns or direction not in ("asc", "desc"):
                    raise ValueError("Invalid sort")
                column = columns[sort_by]
                order = ((self.tasks.c.next_run.is_(None),) if sort_by == "next_run" else ()) + (
                    column.desc() if direction == "desc" else column.asc(), self.tasks.c.id)
            else:
                order = (self.tasks.c.next_run.is_(None), self.tasks.c.next_run, self.tasks.c.id) if sort_next else (self.tasks.c.created_at, self.tasks.c.id)
            rows = conn.execute(query.order_by(*order)
                                .limit(limit).offset(offset)).mappings()
            return [Task.model_validate(dict(row)) for row in rows]

    def upcoming(self, limit: int = 10):
        """Return the next scheduled occurrences without exposing task prompts."""
        if not 1 <= limit <= 50:
            raise ValueError("Invalid limit")
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.tasks.c.id, self.tasks.c.next_run,
                func.json_extract(self.tasks.c.definition, "$.name").label("name"))
                .where(self.tasks.c.enabled.is_(True), self.tasks.c.next_run.is_not(None))
                .order_by(self.tasks.c.next_run, self.tasks.c.id).limit(limit)).mappings()
            return [dict(row) for row in rows]

    def enabled_event_entities(self) -> list[str]:
        """Only state entities referenced by enabled tasks need monitoring."""
        entity = func.json_extract(self.tasks.c.definition, "$.schedule.entity_id")
        with self.engine.connect() as conn:
            rows = conn.execute(select(entity).where(
                self.tasks.c.enabled.is_(True),
                func.json_extract(self.tasks.c.definition, "$.schedule.kind") == "state",
            ).distinct().order_by(entity).limit(3000)).scalars()
            return [item for item in rows if isinstance(item, str)]

    @staticmethod
    def _next(definition: TaskDefinition, now: int, enabled: bool) -> int | None:
        # Validate even disabled schedules, to avoid impossible dormant tasks.
        if isinstance(definition.schedule, StateTrigger):
            return None  # An approved HA state transition queues at most one run.
        next_run = definition.schedule.next_after(now)
        if next_run is None:
            raise TaskConflict("One-off schedule must be in the future")
        return next_run if enabled else None

    @staticmethod
    def _check_prompt_reference(conn, definition):
        if retired_ai_task(definition.payload):
            raise TaskConflict(RETIRED_AI_TASK_ERROR)
        slug = definition.payload.get("prompt_slug")
        if slug and not conn.execute(text("SELECT 1 FROM prompts WHERE slug=:slug"), {"slug": slug}).first():
            raise TaskConflict("Saved prompt not found")

    def create(self, definition: TaskDefinition, now: int, *, enabled: bool = False,
               actor_id: str | None = None) -> Task:
        task_id = str(uuid4())
        next_run = self._next(definition, now, enabled)
        with self._write() as conn:
            self._check_prompt_reference(conn, definition)
            if conn.execute(select(func.count()).select_from(self.tasks)).scalar_one() >= MAX_TASKS:
                raise TaskConflict("Task limit reached")
            conn.execute(insert(self.tasks).values(
                id=task_id, definition=definition.model_dump(mode="json"), enabled=enabled,
                next_run=next_run, created_at=now, updated_at=now, owner_id=actor_id,
                created_by=actor_id, updated_by=actor_id))
            self._audit(conn, actor_id, "task.create", task_id)
            return self._get(conn, task_id)

    def _assert_idle(self, conn, task_id: str) -> None:
        if conn.execute(select(self.runs.c.id).where(
                self.runs.c.task_id == task_id, self.runs.c.status == "running")).first():
            raise TaskConflict("Task is running")

    def edit(self, task_id: str, definition: TaskDefinition, now: int,
             *, actor_id: str | None = None) -> Task:
        with self._write() as conn:
            task = self._get(conn, task_id)
            self._assert_idle(conn, task_id)
            if retired_ai_task(task.definition.payload) and (definition.handler != "ha.prompt" or not (definition.payload.get("prompt") or definition.payload.get("prompt_slug"))):
                raise TaskConflict(RETIRED_AI_TASK_ERROR)
            if task.enabled and task.definition.handler != definition.handler:
                raise TaskConflict("Disable the task before changing its action")
            self._check_prompt_reference(conn, definition)
            # A panel edit must not silently convert an MCP-owned task into arbitrary
            # Jinja that the execution authorization would subsequently reject.
            if (any(marker in (definition.payload.get("prompt") or "") for marker in ("{{", "{%", "{#"))
                    and conn.execute(text("SELECT 1 FROM users WHERE id=:owner AND external_subject='mcp:tasks'"),
                                     {"owner": task.owner_id}).first()):
                raise TaskConflict("MCP-owned tasks cannot use inline Jinja; create a new task in the panel instead")
            # Preserve the pending occurrence when editing non-schedule fields.
            next_run = (task.next_run if task.definition.schedule == definition.schedule
                        and not isinstance(definition.schedule, StateTrigger)
                        else self._next(definition, now, task.enabled))
            conn.execute(update(self.tasks).where(self.tasks.c.id == task_id).values(
                definition=definition.model_dump(mode="json"), next_run=next_run,
                updated_at=now, updated_by=actor_id))
            self._audit(conn, actor_id, "task.update", task_id)
            return self._get(conn, task_id)

    def set_enabled(self, task_id: str, enabled: bool, now: int,
                    *, actor_id: str | None = None) -> Task:
        with self._write() as conn:
            task = self._get(conn, task_id)
            if enabled and retired_ai_task(task.definition.payload):
                raise TaskConflict(RETIRED_AI_TASK_ERROR)
            if enabled and task.definition.handler == "ha.script":
                raise TaskConflict("Legacy script tasks must be converted to prompts")
            if task.enabled == enabled:
                return task
            next_run = self._next(task.definition, now, True) if enabled else None
            conn.execute(update(self.tasks).where(self.tasks.c.id == task_id).values(
                enabled=enabled, next_run=next_run, updated_at=now, updated_by=actor_id))
            self._audit(conn, actor_id, "task.enable" if enabled else "task.disable", task_id)
            return self._get(conn, task_id)

    def delete(self, task_id: str, *, actor_id: str | None = None) -> None:
        with self._write() as conn:
            self._get(conn, task_id)
            self._assert_idle(conn, task_id)
            conn.execute(delete(self.tasks).where(self.tasks.c.id == task_id))
            self._audit(conn, actor_id, "task.delete", task_id)

    def queue_state_event(self, event: StateEvent, now: int) -> int:
        """Coalesce events into the normal single-worker queue, never create a backlog."""
        # Refuse stale/future or unchanged events; HA uses UTC wall time.
        if not now - 30 <= event.occurred_at <= now + 5 or event.old_state == event.new_state:
            return 0
        queued = 0
        with self._write() as conn:
            rows = conn.execute(select(self.tasks).where(
                self.tasks.c.enabled.is_(True), self.tasks.c.next_run.is_(None),
                func.json_extract(self.tasks.c.definition, "$.schedule.kind") == "state",
                func.json_extract(self.tasks.c.definition, "$.schedule.entity_id") == event.entity_id,
                ~self._running_tasks())).mappings().all()
            for row in rows:
                task = Task.model_validate(dict(row))
                if retired_ai_task(task.definition.payload):
                    conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(enabled=False, next_run=None, updated_at=now))
                    continue
                schedule = task.definition.schedule
                if not isinstance(schedule, StateTrigger) or not schedule.matches(event):
                    continue
                # Manual and automatic runs both participate in the cooldown.
                last = conn.execute(select(func.max(self.runs.c.started_at)).where(
                    self.runs.c.task_id == task.id)).scalar_one()
                if last is not None and now - last < schedule.cooldown_seconds:
                    continue
                conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(
                    next_run=now, updated_at=now))
                queued += 1
        return queued

    def next_due(self) -> int | None:
        with self.engine.connect() as conn:
            return conn.execute(select(func.min(self.tasks.c.next_run)).where(
                self.tasks.c.enabled.is_(True), ~self._running_tasks())).scalar_one()

    def _running_tasks(self):
        return select(self.runs.c.id).where(
            self.runs.c.task_id == self.tasks.c.id, self.runs.c.status == "running").exists()

    def _prune(self, conn, task_id: str) -> None:
        old = select(self.runs.c.id).where(self.runs.c.task_id == task_id,
            self.runs.c.status != "running").order_by(
            self.runs.c.started_at.desc(), self.runs.c.id.desc()).offset(HISTORY_LIMIT)
        conn.execute(delete(self.runs).where(self.runs.c.id.in_(old)))

    def claim(self, now: int, *, task_id: str | None = None, actor_id: str | None = None) -> tuple[Task, Run] | None:
        """Claim the next due task, or explicitly request an enabled task manually."""
        with self._write() as conn:
            if task_id is not None:
                task = self._get(conn, task_id)
                if retired_ai_task(task.definition.payload):
                    raise TaskConflict(RETIRED_AI_TASK_ERROR)
                if not task.enabled:
                    raise TaskConflict("Task is disabled")
                self._assert_idle(conn, task_id)
                if isinstance(task.definition.schedule, StateTrigger):
                    # A manual run supersedes any pending transition.
                    conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(next_run=None))
            else:
                row = conn.execute(select(self.tasks).where(
                    self.tasks.c.enabled.is_(True), self.tasks.c.next_run <= now,
                    ~self._running_tasks()).order_by(self.tasks.c.next_run, self.tasks.c.id)
                    .limit(1)).mappings().first()
                if row is None:
                    return None
                task = Task.model_validate(dict(row))
                if retired_ai_task(task.definition.payload):
                    conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(enabled=False, next_run=None, updated_at=now))
                    return None
            due = task.next_run if task_id is None else None
            skipped = False
            if due is not None:
                age = now - due
                schedule = task.definition.schedule
                skipped = age > MISFIRE_GRACE and (
                    isinstance(schedule, StateTrigger) or task.definition.misfire == "skip" or age > MAX_CATCHUP_AGE)
                if isinstance(schedule, Interval):
                    # Preserve cadence and coalesce all missed intervals.
                    next_run = due + ((now - due) // schedule.seconds + 1) * schedule.seconds
                elif isinstance(schedule, StateTrigger):
                    next_run = None
                else:
                    next_run = schedule.next_after(now)
                conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(
                    next_run=next_run, enabled=isinstance(schedule, StateTrigger) or next_run is not None, updated_at=now))
            values = dict(id=str(uuid4()), task_id=task.id, scheduled_at=due, started_at=now,
                          finished_at=now if skipped else None,
                          status="skipped" if skipped else "running",
                          detail="misfire" if skipped else None)
            conn.execute(insert(self.runs).values(**values))
            if task_id is not None:
                self._audit(conn, actor_id, "task.run", task_id)
            self._prune(conn, task.id)
            return task, Run.model_validate(values)

    def finish(self, run_id: str, now: int, status: str, detail: str | None = None, output: str | None = None) -> None:
        if status not in {"succeeded", "failed", "interrupted", "timed_out"}:
            raise ValueError("Invalid completion status")
        with self._write() as conn:
            result = conn.execute(update(self.runs).where(
                self.runs.c.id == run_id, self.runs.c.status == "running").values(
                status=status, finished_at=now, detail=detail, output=output[:4000] if output else None))
            if result.rowcount != 1:
                raise TaskConflict("Run is no longer active")
            task_id = conn.execute(select(self.runs.c.task_id).where(self.runs.c.id == run_id)).scalar_one()
            self._prune(conn, task_id)

    def cleanup_completed(self, now: int) -> int:
        """Delete completed one-off tasks after their explicitly saved retention period."""
        with self._write() as conn:
            rows = conn.execute(text("""
                SELECT t.id FROM tasks t
                WHERE t.enabled=0 AND t.next_run IS NULL
                  AND json_extract(t.definition, '$.schedule.kind')='once'
                  AND json_type(t.definition, '$.retention_days')='integer'
                  AND NOT EXISTS (SELECT 1 FROM task_runs r WHERE r.task_id=t.id AND r.status='running')
                  AND EXISTS (SELECT 1 FROM task_runs r WHERE r.id=(
                    SELECT r2.id FROM task_runs r2 WHERE r2.task_id=t.id
                    ORDER BY r2.started_at DESC, r2.id DESC LIMIT 1)
                    AND r.status='succeeded' AND r.finished_at IS NOT NULL
                    AND r.finished_at + json_extract(t.definition, '$.retention_days') * 86400 <= :now)
            """), {"now": now}).scalars().all()
            if rows:
                conn.execute(delete(self.tasks).where(self.tasks.c.id.in_(rows)))
            return len(rows)

    def recover(self, now: int) -> int:
        """Call at startup with exclusive ownership of the scheduler process."""
        with self._write() as conn:
            # Disable retired scheduled AI Task definitions before scheduling starts.
            # Preserve the exact definition and run history for manual conversion.
            rows = conn.execute(select(self.tasks.c.id, self.tasks.c.definition).where(
                self.tasks.c.enabled.is_(True) | self.tasks.c.next_run.is_not(None))).all()
            retired = [row.id for row in rows if retired_ai_task(row.definition.get("payload", {}))
                       or row.definition.get("schedule", {}).get("kind") == "state"
                       or str(row.definition.get("payload", {}).get("target", "")).startswith("assist_satellite.")]
            if retired:
                conn.execute(update(self.tasks).where(self.tasks.c.id.in_(retired)).values(
                    enabled=False, next_run=None, updated_at=now))
            # State events are live-only. Drop pending transitions on app restart.
            conn.execute(update(self.tasks).where(
                func.json_extract(self.tasks.c.definition, "$.schedule.kind") == "state"
            ).values(next_run=None))
            ids = conn.execute(select(self.runs.c.task_id).where(self.runs.c.status == "running")).scalars().all()
            result = conn.execute(update(self.runs).where(self.runs.c.status == "running").values(
                status="interrupted", detail="uncertain_outcome", finished_at=now))
            for task_id in ids:
                self._prune(conn, task_id)
            return result.rowcount

    def history(self, task_id: str, *, limit: int = 50, offset: int = 0, sort_by: str = "started_at", direction: str = "desc") -> list[Run]:
        if not 1 <= limit <= HISTORY_LIMIT or offset < 0:
            raise ValueError("Invalid pagination")
        with self.engine.connect() as conn:
            self._get(conn, task_id)
            columns = {name: self.runs.c[name] for name in ("started_at", "scheduled_at", "status", "finished_at")}
            if sort_by not in columns or direction not in ("asc", "desc"):
                raise ValueError("Invalid sort")
            column = columns[sort_by]
            rows = conn.execute(select(self.runs).where(self.runs.c.task_id == task_id)
                .order_by(column.is_(None), column.desc() if direction == "desc" else column.asc(), self.runs.c.id.desc())
                .limit(limit).offset(offset)).mappings()
            return [Run.model_validate(dict(row)) for row in rows]
