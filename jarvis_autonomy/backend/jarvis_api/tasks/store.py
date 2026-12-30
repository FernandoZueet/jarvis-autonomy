"""SQLite repository. Claims and schedule advancement are one transaction."""
from __future__ import annotations
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import MetaData, Table, select, update, delete, insert, func, text
from sqlalchemy.engine import Engine

from .models import Interval, Run, Task, TaskDefinition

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

    def list(self, *, limit: int = 100, offset: int = 0, owner_id: str | None = None) -> list[Task]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("Invalid pagination")
        with self.engine.connect() as conn:
            query = select(self.tasks)
            if owner_id is not None:
                query = query.where(self.tasks.c.owner_id == owner_id)
            rows = conn.execute(query.order_by(self.tasks.c.created_at, self.tasks.c.id)
                                .limit(limit).offset(offset)).mappings()
            return [Task.model_validate(dict(row)) for row in rows]

    @staticmethod
    def _next(definition: TaskDefinition, now: int, enabled: bool) -> int | None:
        # Validate even disabled schedules, to avoid impossible dormant tasks.
        next_run = definition.schedule.next_after(now)
        if next_run is None:
            raise TaskConflict("One-off schedule must be in the future")
        return next_run if enabled else None

    @staticmethod
    def _check_prompt_reference(conn, definition):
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
            if task.enabled and task.definition.handler != definition.handler:
                raise TaskConflict("Disable the task before changing its action")
            self._check_prompt_reference(conn, definition)
            # Preserve the pending occurrence when editing non-schedule fields.
            next_run = (task.next_run if task.definition.schedule == definition.schedule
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
                if not task.enabled:
                    raise TaskConflict("Task is disabled")
                self._assert_idle(conn, task_id)
            else:
                row = conn.execute(select(self.tasks).where(
                    self.tasks.c.enabled.is_(True), self.tasks.c.next_run <= now,
                    ~self._running_tasks()).order_by(self.tasks.c.next_run, self.tasks.c.id)
                    .limit(1)).mappings().first()
                if row is None:
                    return None
                task = Task.model_validate(dict(row))
            due = task.next_run if task_id is None else None
            skipped = False
            if due is not None:
                age = now - due
                skipped = age > MISFIRE_GRACE and (
                    task.definition.misfire == "skip" or age > MAX_CATCHUP_AGE)
                schedule = task.definition.schedule
                if isinstance(schedule, Interval):
                    # Preserve cadence and coalesce all missed intervals.
                    next_run = due + ((now - due) // schedule.seconds + 1) * schedule.seconds
                else:
                    next_run = schedule.next_after(now)
                conn.execute(update(self.tasks).where(self.tasks.c.id == task.id).values(
                    next_run=next_run, enabled=next_run is not None, updated_at=now))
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

    def recover(self, now: int) -> int:
        """Call at startup with exclusive ownership of the scheduler process."""
        with self._write() as conn:
            ids = conn.execute(select(self.runs.c.task_id).where(self.runs.c.status == "running")).scalars().all()
            result = conn.execute(update(self.runs).where(self.runs.c.status == "running").values(
                status="interrupted", detail="uncertain_outcome", finished_at=now))
            for task_id in ids:
                self._prune(conn, task_id)
            return result.rowcount

    def history(self, task_id: str, *, limit: int = 50, offset: int = 0) -> list[Run]:
        if not 1 <= limit <= HISTORY_LIMIT or offset < 0:
            raise ValueError("Invalid pagination")
        with self.engine.connect() as conn:
            self._get(conn, task_id)
            rows = conn.execute(select(self.runs).where(self.runs.c.task_id == task_id)
                .order_by(self.runs.c.started_at.desc(), self.runs.c.id.desc())
                .limit(limit).offset(offset)).mappings()
            return [Run.model_validate(dict(row)) for row in rows]
