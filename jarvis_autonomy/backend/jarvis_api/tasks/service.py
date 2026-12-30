"""Application service for the test-only task workspace."""
from __future__ import annotations
from asyncio import to_thread
from typing import Literal

from pydantic import Field

from ..panel import PanelActor
from .models import Model, Run, Schedule, Task, TaskDefinition
from .scheduler import TaskScheduler
from .store import TaskConflict, TaskStore

TEST_HANDLER = "system.record"


class TaskInput(Model):
    name: str = Field(min_length=1, max_length=120)
    schedule: Schedule
    misfire: Literal["skip", "run_once"] = "skip"

    def definition(self) -> TaskDefinition:
        # No user-supplied handlers or executable payloads are permitted.
        return TaskDefinition(name=self.name, schedule=self.schedule, misfire=self.misfire,
                              handler=TEST_HANDLER)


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

    async def _test_task(self, task_id: str) -> Task:
        task = await self.get(task_id)
        if task.definition.handler != TEST_HANDLER:
            raise TaskConflict("This task is not supported by the test workspace")
        return task

    async def create(self, data: TaskInput, actor: PanelActor) -> Task:
        return await to_thread(self.store.create, data.definition(), self.scheduler.now(),
                               actor_id=actor.id)

    async def edit(self, task_id: str, data: TaskInput, actor: PanelActor) -> Task:
        await self._test_task(task_id)
        task = await to_thread(self.store.edit, task_id, data.definition(), self.scheduler.now(),
                               actor_id=actor.id)
        self.scheduler.wake()
        return task

    async def enable(self, task_id: str, data: SetEnabled, actor: PanelActor) -> Task:
        await self._test_task(task_id)
        task = await to_thread(self.store.set_enabled, task_id, data.enabled, self.scheduler.now(),
                               actor_id=actor.id)
        self.scheduler.wake()
        return task

    async def delete(self, task_id: str, actor: PanelActor) -> None:
        await self._test_task(task_id)
        await to_thread(self.store.delete, task_id, actor_id=actor.id)
        self.scheduler.wake()

    async def history(self, task_id: str, limit: int, offset: int) -> list[Run]:
        return await to_thread(self.store.history, task_id, limit=limit, offset=offset)

    async def run(self, task_id: str, actor: PanelActor) -> Run:
        await self._test_task(task_id)
        result = await self.scheduler.run_one(task_id, actor_id=actor.id, wait=False)
        if result is None:
            raise TaskConflict("No run was claimed")
        self.scheduler.wake()
        return result
