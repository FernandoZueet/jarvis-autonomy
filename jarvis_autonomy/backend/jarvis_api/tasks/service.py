"""Application service with separate panel and native capabilities."""
from __future__ import annotations
from asyncio import to_thread
from typing import Literal

from pydantic import Field

from ..panel import PanelActor
from ..prompts.models import MAX_TEMPLATE, Slug, Variables
from .dispatch import PROMPT_HANDLER, PROMPT_MAX_LENGTH, TargetFields
from .models import Model, Run, Schedule, Task, TaskDefinition, StateTrigger, retired_ai_task, RETIRED_AI_TASK_ERROR
from .scheduler import TaskScheduler
from .store import TaskConflict, TaskStore

TEST_HANDLER = "system.record"


class TaskInput(TargetFields, Variables):
    name: str = Field(min_length=1, max_length=120)
    schedule: Schedule
    misfire: Literal["skip", "run_once"] = "skip"
    prompt: str | None = Field(default=None, min_length=1, max_length=MAX_TEMPLATE)

    prompt_slug: Slug | None = None

    def definition(self, actor: PanelActor) -> TaskDefinition:
        if isinstance(self.schedule, StateTrigger):
            raise TaskConflict("State-change schedules are retired; choose a time schedule")
        if self.target and self.target.startswith("assist_satellite."):
            raise TaskConflict("Voice satellite destinations are retired; choose a conversation agent")
        prompt = self.prompt.strip() if self.prompt else None
        if self.prompt and not prompt:
            raise TaskConflict("Prompt cannot be blank")
        if prompt and self.prompt_slug:
            raise TaskConflict("Choose either text or a saved prompt")
        jinja = bool(prompt and any(marker in prompt for marker in ("{{", "{%", "{#")))
        if prompt and not jinja and len(prompt) > PROMPT_MAX_LENGTH:
            raise TaskConflict("Plain text exceeds 3000 characters")
        if self.variables and not (self.prompt_slug or jinja):
            raise TaskConflict("Variables require a Jinja template")
        active = bool(prompt or self.prompt_slug)
        if not active and (self.target or self.message):
            raise TaskConflict("A destination requires a prompt")
        payload = {"prompt": prompt} if prompt else {}
        if self.prompt_slug:
            payload.update(prompt_slug=self.prompt_slug, variables=self.variables)
        elif jinja and self.variables:
            payload["variables"] = self.variables
        if self.target:
            payload["target"] = self.target
        if self.message:
            payload["message"] = self.message.strip()
        return TaskDefinition(name=self.name, schedule=self.schedule, misfire=self.misfire,
                              handler=PROMPT_HANDLER if active else TEST_HANDLER,
                              payload=payload,
                              timeout_seconds=60 if active else 30)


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
        if task.definition.handler not in (TEST_HANDLER, PROMPT_HANDLER, "ha.script"):
            raise TaskConflict("Unknown task action")
        return task

    async def create(self, data: TaskInput, actor: PanelActor, *, enabled: bool = False) -> Task:
        task = await to_thread(self.store.create, data.definition(actor), self.scheduler.now(),
                               enabled=enabled, actor_id=actor.id)
        if enabled:
            self.scheduler.wake()
        return task

    async def edit(self, task_id: str, data: TaskInput, actor: PanelActor) -> Task:
        existing = await self._authorized_task(task_id, actor)
        definition = data.definition(actor)
        # Changing action types requires a disabled task; also enforced transactionally.
        if existing.definition.handler != definition.handler and existing.enabled:
            raise TaskConflict("Disable the task before changing its action")
        task = await to_thread(self.store.edit, task_id, definition, self.scheduler.now(),
                               actor_id=actor.id)
        self.scheduler.wake()
        return task

    async def enable(self, task_id: str, data: SetEnabled, actor: PanelActor) -> Task:
        existing = await self._authorized_task(task_id, actor)
        if data.enabled and (isinstance(existing.definition.schedule, StateTrigger) or str(existing.definition.payload.get("target", "")).startswith("assist_satellite.")):
            raise TaskConflict("Retired task: choose a time schedule and conversation agent")
        if data.enabled and retired_ai_task(existing.definition.payload):
            raise TaskConflict(RETIRED_AI_TASK_ERROR)
        if data.enabled and existing.definition.handler == "ha.script":
            raise TaskConflict("Legacy script tasks must be converted to prompts")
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
        existing = await self._authorized_task(task_id, actor)
        if isinstance(existing.definition.schedule, StateTrigger) or str(existing.definition.payload.get("target", "")).startswith("assist_satellite."):
            raise TaskConflict("Retired task: choose a time schedule and conversation agent")
        if existing.definition.handler == "ha.script":
            raise TaskConflict("Legacy script tasks must be converted to prompts")
        if retired_ai_task(existing.definition.payload):
            raise TaskConflict(RETIRED_AI_TASK_ERROR)
        result = await self.scheduler.run_one(task_id, actor_id=actor.id, wait=False)
        if result is None:
            raise TaskConflict("No run was claimed")
        self.scheduler.wake()
        return result
