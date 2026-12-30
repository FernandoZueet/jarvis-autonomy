"""One in-flight, non-replayable handoff to the trusted HA integration."""
import asyncio
import time
from dataclasses import dataclass

from .models import Model, Task, Run
from .store import TaskConflict
from pydantic import Field

SCRIPT_HANDLER = "ha.script"
SCRIPT_PATTERN = r"^script\.[a-z0-9_]{1,100}$"


class DispatchJob(Model):
    run_id: str
    script: str = Field(pattern=SCRIPT_PATTERN)
    expires_at: int


class DispatchResult(Model):
    ok: bool = Field(strict=True)


@dataclass
class Pending:
    job: DispatchJob
    result: asyncio.Future[bool]
    delivered: bool = False


class ScriptDispatch:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.pending: Pending | None = None

    async def execute(self, task: Task, run: Run) -> None:
        if not self.enabled or self.pending is not None:
            raise TaskConflict("Script dispatch unavailable")
        job = DispatchJob(run_id=run.id, script=task.definition.payload.get("script"),
                          expires_at=int(time.time()) + task.definition.timeout_seconds)
        pending = Pending(job, asyncio.get_running_loop().create_future())
        self.pending = pending
        try:
            if not await pending.result:
                raise TaskConflict("Script execution rejected or failed")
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
        pending.result.set_result(result.ok)
