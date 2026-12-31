"""One in-flight, non-replayable handoff to the trusted HA integration."""
import asyncio
import time
from dataclasses import dataclass
from typing import Generic, TypeVar, Literal
from ..prompts.models import RenderInput, MAX_TEMPLATE, Variables

from .models import Model, Task, Run, StateTrigger, ENTITY_ID_PATTERN, retired_ai_task, RETIRED_AI_TASK_ERROR
from .store import TaskConflict
from pydantic import Field, field_validator, model_validator

PROMPT_HANDLER = "ha.prompt"
PROMPT_MAX_LENGTH = 3000
TARGET_PATTERN = r"^(conversation|assist_satellite)\.[a-z0-9_]{1,100}$"


class TargetFields(Model):
    target: str | None = Field(default=None, pattern=TARGET_PATTERN)
    message: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def check_target(self):
        satellite = self.target is not None and self.target.startswith("assist_satellite.")
        if (satellite and not (self.message and self.message.strip())) or (not satellite and self.message is not None):
            raise ValueError("An opening message is required only for satellite conversations")
        return self


class TargetInventory(Model):
    default_agent: str | None = Field(default=None, pattern=r"^conversation\.[a-z0-9_]{1,100}$")
    targets: list[str] = Field(default_factory=list, max_length=102)
    default_ai_task: str | None = Field(default=None, pattern=r"^ai_task\.[a-z0-9_]{1,100}$")
    event_entities: list[str] = Field(default_factory=list, max_length=3000)
    templates_enabled: bool = False

    @field_validator("targets")
    @classmethod
    def scheduled_targets(cls, value):
        import re
        legacy = r"^ai_task\.[a-z0-9_]{1,100}$"
        if any(not (re.fullmatch(TARGET_PATTERN, item) or re.fullmatch(legacy, item)) for item in value):
            raise ValueError("Invalid target entity")
        # Older companions can still report AI Task entities for the former scheduled action.
        return [item for item in value if re.fullmatch(TARGET_PATTERN, item)]

    @model_validator(mode="after")
    def check_targets(self):
        import re
        if any(not re.fullmatch(ENTITY_ID_PATTERN, item) for item in self.event_entities):
            raise ValueError("Invalid event entity")
        return self


class DispatchJob(TargetFields, Variables):
    run_id: str
    prompt: str | None = Field(default=None, min_length=1, max_length=PROMPT_MAX_LENGTH)
    template: str | None = Field(default=None, min_length=1, max_length=MAX_TEMPLATE)
    expires_at: int
    event_entity: str | None = Field(default=None, pattern=ENTITY_ID_PATTERN)


class DispatchResult(Model):
    ok: bool = Field(strict=True)
    output: str | None = Field(default=None, max_length=4000)
    error: Literal["template_disabled", "template_invalid", "template_expensive", "template_length"] | None = None


class RenderJob(RenderInput):
    run_id: str
    expires_at: int


Job = TypeVar("Job", DispatchJob, RenderJob)


@dataclass
class Pending(Generic[Job]):
    job: Job
    result: asyncio.Future[DispatchResult]
    delivered: bool = False


class Handoff(Generic[Job]):
    """One in-flight request; do not replay uncertain delivery."""
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.pending: Pending[Job] | None = None

    async def submit(self, job: Job) -> str | None:
        if not self.enabled or self.pending is not None:
            raise TaskConflict("Dispatch unavailable or busy")
        pending = Pending(job, asyncio.get_running_loop().create_future())
        self.pending = pending
        try:
            result = await pending.result
            if not result.ok:
                messages = {
                    "template_disabled": "Verify the Home Assistant integration connection",
                    "template_invalid": "Invalid Jinja template or missing variable",
                    "template_expensive": "Template exceeded the rendering safety check",
                    "template_length": "Template result must contain 1 to 3000 characters",
                }
                raise TaskConflict(messages.get(result.error, "Dispatch rejected or failed; check integration configuration and template"))
            return result.output
        finally:
            self.pending = None

    def take(self) -> Job | None:
        pending = self.pending
        if (pending is None or pending.delivered or pending.result.done()
                or pending.job.expires_at <= time.time()):
            return None
        pending.delivered = True
        return pending.job

    def finish(self, run_id: str, result: DispatchResult) -> None:
        pending = self.pending
        if (pending is None or not pending.delivered or pending.job.run_id != run_id
                or pending.result.done() or pending.job.expires_at <= time.time()):
            raise TaskConflict("Dispatch is no longer active")
        pending.result.set_result(result)


class PromptDispatch(Handoff[DispatchJob]):
    async def execute(self, task: Task, run: Run, template: str | None = None) -> str | None:
        payload = task.definition.payload
        if retired_ai_task(payload):
            raise TaskConflict(RETIRED_AI_TASK_ERROR)
        return await self.submit(DispatchJob(run_id=run.id, prompt=None if template is not None else payload.get("prompt"),
            template=template, variables=payload.get("variables", {}), target=payload.get("target"),
            message=payload.get("message"),
            event_entity=task.definition.schedule.entity_id if isinstance(task.definition.schedule, StateTrigger) else None,
            expires_at=int(time.time()) + task.definition.timeout_seconds))


class RenderDispatch(Handoff[RenderJob]):
    def __init__(self, enabled: bool):
        super().__init__(enabled)
        self._available_at: float | None = None

    def mark_available(self, available: bool):
        self._available_at = time.monotonic() if available else None

    def is_available(self):
        return self.enabled and self._available_at is not None and time.monotonic() - self._available_at <= 120

    async def render(self, data: RenderInput) -> str:
        if not self.is_available():
            raise TaskConflict("Verify the Home Assistant integration connection")
        from uuid import uuid4
        try:
            async with asyncio.timeout(20):
                output = await self.submit(RenderJob(**data.model_dump(), run_id=str(uuid4()),
                                                     expires_at=int(time.time()) + 20))
        except TimeoutError:
            raise TaskConflict("Template renderer unavailable or timed out") from None
        if not output or len(output) > PROMPT_MAX_LENGTH:
            raise TaskConflict("Template result is empty or too long")
        return output
