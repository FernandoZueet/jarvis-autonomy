"""One in-flight, non-replayable handoff to the trusted HA integration."""
import asyncio
import time
from dataclasses import dataclass

from .models import Model, Task, Run
from .store import TaskConflict
from pydantic import Field, model_validator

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
    targets: list[str] = Field(default_factory=list, max_length=101)

    @model_validator(mode="after")
    def check_targets(self):
        import re
        if any(not re.fullmatch(TARGET_PATTERN, item) for item in self.targets):
            raise ValueError("Invalid target entity")
        return self


class DispatchJob(TargetFields):
    run_id: str
    prompt: str = Field(min_length=1, max_length=PROMPT_MAX_LENGTH)
    expires_at: int


class DispatchResult(Model):
    ok: bool = Field(strict=True)
    output: str | None = Field(default=None, max_length=4000)


@dataclass
class Pending:
    job: DispatchJob
    result: asyncio.Future[DispatchResult]
    delivered: bool = False


class PromptDispatch:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.pending: Pending | None = None

    async def execute(self, task: Task, run: Run) -> str | None:
        if not self.enabled or self.pending is not None:
            raise TaskConflict("Prompt dispatch unavailable")
        job = DispatchJob(run_id=run.id, prompt=task.definition.payload.get("prompt"),
                          target=task.definition.payload.get("target"), message=task.definition.payload.get("message"),
                          expires_at=int(time.time()) + task.definition.timeout_seconds)
        pending = Pending(job, asyncio.get_running_loop().create_future())
        self.pending = pending
        try:
            result = await pending.result
            if not result.ok:
                raise TaskConflict("Prompt execution rejected or failed")
            return result.output
        finally:
            self.pending = None

    def take(self) -> DispatchJob | None:
        pending = self.pending
        if (pending is None or pending.delivered or pending.result.done()
                or pending.job.expires_at <= time.time()):
            return None
        # A lost response is deliberately not delivered again.
        pending.delivered = True
        return pending.job

    def finish(self, run_id: str, result: DispatchResult) -> None:
        pending = self.pending
        if (pending is None or not pending.delivered or pending.job.run_id != run_id
                or pending.result.done() or pending.job.expires_at <= time.time()):
            raise TaskConflict("Dispatch is no longer active")
        pending.result.set_result(result)
