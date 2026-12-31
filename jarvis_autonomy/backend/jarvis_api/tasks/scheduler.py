"""Single-worker async execution loop with an explicit handler allowlist."""
import asyncio
from collections.abc import Awaitable, Callable, Mapping
import logging
import time

from .models import Run, Task
from .store import TaskConflict, TaskStore

_LOG = logging.getLogger(__name__)
Handler = Callable[[Task, Run], Awaitable[str | None]]


class TaskScheduler:
    def __init__(self, store: TaskStore, handlers: Mapping[str, Handler],
                 *, clock: Callable[[], float] = time.time):
        self.store = store
        self.handlers = dict(handlers)
        self.clock = clock
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()

    def now(self) -> int:
        return int(self.clock())

    def wake(self) -> None:
        """Call on the event-loop thread after a committed task mutation."""
        self._wake.set()

    async def run_one(self, task_id: str | None = None, *, actor_id: str | None = None,
                      wait: bool = True) -> Run | None:
        # Limit all dispatch to one at a time; reject rather than queue manual calls.
        if not wait and self._lock.locked():
            raise TaskConflict("Scheduler is busy; try again")
        async with self._lock:
            # Shield a durable claim: cancellation must not lose the claimed run.
            claim = asyncio.create_task(asyncio.to_thread(self.store.claim, self.now(), task_id=task_id, actor_id=actor_id))
            try:
                claimed = await asyncio.shield(claim)
            except asyncio.CancelledError:
                claimed = await claim
                if claimed is not None and claimed[1].status == "running":
                    await asyncio.to_thread(self.store.finish, claimed[1].id, self.now(),
                                            "interrupted", "uncertain_outcome")
                raise
            if claimed is None:
                return None
            task, run = claimed
            if run.status == "skipped":
                return run
            status, detail = "succeeded", None
            output = None
            try:
                handler = self.handlers.get(task.definition.handler)
                if handler is None:
                    status, detail = "failed", "handler_not_registered"
                else:
                    async with asyncio.timeout(task.definition.timeout_seconds):
                        output = await handler(task, run)
            except TimeoutError:
                status, detail = "timed_out", "uncertain_outcome"
            except asyncio.CancelledError:
                await asyncio.to_thread(self.store.finish, run.id, self.now(),
                                        "interrupted", "uncertain_outcome")
                raise
            except Exception:
                # Do not persist sensitive exception messages or payloads.
                status, detail = "failed", "handler_error"
            finished_at = self.now()
            await asyncio.to_thread(self.store.finish, run.id, finished_at, status, detail, output)
            return run.model_copy(update={"status": status, "detail": detail, "finished_at": finished_at, "output": output[:4000] if output else None})

    async def serve(self, *, recover: bool = True) -> None:
        """Run only in the sole scheduler process; cancel for graceful shutdown."""
        if recover:
            await asyncio.to_thread(self.store.recover, self.now())
        while True:
            self._wake.clear()
            try:
                await asyncio.to_thread(self.store.cleanup_completed, self.now())
                if await self.run_one() is not None:
                    await asyncio.sleep(0)
                    continue
                due = await asyncio.to_thread(self.store.next_due)
                # Recheck wall clock at most once per minute, even when empty.
                delay = 60 if due is None else max(0, min(60, due - self.now()))
            except Exception:
                _LOG.error("Scheduler storage operation failed; retrying in 30 seconds")
                delay = 30
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except TimeoutError:
                pass
