"""Application service with separate panel and native capabilities."""
from __future__ import annotations
from asyncio import to_thread
from typing import Literal

from pydantic import Field

from ..panel import PanelActor
from .dispatch import SCRIPT_HANDLER, SCRIPT_PATTERN
from .models import Model, Run, Schedule, Task, TaskDefinition
from .scheduler import TaskScheduler
from .store import TaskConflict, TaskStore

TEST_HANDLER = "system.record"


class TaskInput(Model):
    name: str = Field(min_length=1, max_length=120)
    schedule: Schedule
    misfire: Literal["skip", "run_once"] = "skip"
    script: str | None = Field(default=None, pattern=SCRIPT_PATTERN)

    def definition(self, actor: PanelActor) -> TaskDefinition:
        if self.script is not None and not actor.can_manage_scripts:
            raise TaskConflict("Script tasks can only be managed by the native integration")
        return TaskDefinition(name=self.name, schedule=self.schedule, misfire=self.misfire,
                              handler=SCRIPT_HANDLER if self.script else TEST_HANDLER,
                              payload={"script": self.script} if self.script else {},
                              timeout_seconds=60 if self.script else 30)


class SetEnabled(Model):
    enabled: bool = Field(strict=True)


async def record_execution(_task: Task, _run: Run) -> None:
    """A successful run records history only; no external side effects."""


class TaskService:
    def __init__(self, store: TaskStore, scheduler: TaskScheduler):
        self.store, self.scheduler = store, scheduler

    async def list(self, limit: int, offset: int) -> list[Task]:
        return await to_thread(self.store.list, limit=limit, offset=offset)

    async def get(self, task_id: str) -> Task:
        return await to_thread(self.store.get, task_id)

    async def _authorized_task(self, task_id: str, actor: PanelActor) -> Task:
        task = await self.get(task_id)
        if task.definition.handler != TEST_HANDLER and (
            task.definition.handler != SCRIPT_HANDLER or not actor.can_manage_scripts
        ):
            raise TaskConflict("This task is managed by the native integration")
        return task

    async def create(self, data: TaskInput, actor: PanelActor) -> Task:
        return await to_thread(self.store.create, data.definition(actor), self.scheduler.now(),
                               actor_id=actor.id)

    async def edit(self, task_id: str, data: TaskInput, actor: PanelActor) -> Task:
        existing = await self._authorized_task(task_id, actor)
        definition = data.definition(actor)
        # Never convert record tasks into real actions or vice versa.
        if existing.definition.handler != definition.handler:
            raise TaskConflict("Task action type cannot be changed")
        task = await to_thread(self.store.edit, task_id, definition, self.scheduler.now(),
                               actor_id=actor.id)
        self.scheduler.wake()
        return task

    async def enable(self, task_id: str, data: SetEnabled, actor: PanelActor) -> Task:
        await self._authorized_task(task_id, actor)
        task = await to_thread(self.store.set_enabled, task_id, data.enabled, self.scheduler.now(),
                               actor_id=actor.id)
        self.scheduler.wake()
        return task

    async def delete(self, task_id: str, actor: PanelActor) -> None:
        await self._authorized_task(task_id, actor)
        await to_thread(self.store.delete, task_id, actor_id=actor.id)
        self.scheduler.wake()

    async def history(self, task_id: str, limit: int, offset: int) -> list[Run]:
        return await to_thread(self.store.history, task_id, limit=limit, offset=offset)

    async def run(self, task_id: str, actor: PanelActor) -> Run:
        await self._authorized_task(task_id, actor)
        result = await self.scheduler.run_one(task_id, actor_id=actor.id, wait=False)
        if result is None:
            raise TaskConflict("No run was claimed")
        self.scheduler.wake()
        return result
