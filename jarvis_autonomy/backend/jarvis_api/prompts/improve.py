"""Short-lived editor assistance over the authenticated Home Assistant bridge.

Drafts and generated suggestions exist in memory only; this does not execute,
render or save a prompt or task. A handed-off job is never replayed.
"""
from __future__ import annotations

import asyncio
from asyncio import to_thread
from dataclasses import dataclass
import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import Field, field_validator, model_validator

from ..panel import panel_actor
from ..tasks.models import Model
from ..tasks.routes import current_inventory, read_json
from ..tasks.store import TaskConflict
from .models import MAX_TEMPLATE, MAX_RENDERED

IMPROVE_TIMEOUT = 55
POLL_FRESHNESS = 20
COOLDOWN = 5
MAX_INSTRUCTIONS = 2000
MAX_BODY = 65_536


def draft_limit(mode: str, text: str) -> int:
    """Use the same inline-template bounds as scheduled task input."""
    if mode == "prompt" or any(marker in text for marker in ("{{", "{%", "{#")):
        return MAX_TEMPLATE
    return MAX_RENDERED


class ImproveInput(Model):
    text: str = Field(max_length=MAX_TEMPLATE)
    instructions: str = Field(default="", max_length=MAX_INSTRUCTIONS)
    mode: Literal["task", "prompt"]

    @field_validator("text", "instructions")
    @classmethod
    def valid_text(cls, value):
        if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
            raise ValueError("Unsupported control characters")
        return value

    @model_validator(mode="after")
    def useful_request(self):
        if not self.text.strip() and not self.instructions.strip():
            raise ValueError("Enter a draft or instructions")
        if len(self.text) > draft_limit(self.mode, self.text):
            raise ValueError("Plain task text exceeds 3000 characters")
        return self


class ImproveJob(ImproveInput):
    run_id: str
    expires_at: int
    target: str = Field(pattern=r"^ai_task\.[a-z0-9_]{1,100}$")


class ImproveResult(Model):
    ok: bool = Field(strict=True)
    output: str | None = Field(default=None, max_length=MAX_TEMPLATE)
    error: Literal["unavailable", "timeout", "invalid_output", "failed"] | None = None


@dataclass(slots=True)
class PendingImprovement:
    job: ImproveJob
    result: asyncio.Future[ImproveResult]
    delivered: bool = False


class ImproveDispatch:
    """Bound manual editor requests independently of scheduled dispatch quota."""

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.pending: PendingImprovement | None = None
        self._last_poll = float("-inf")
        self._next_start = float("-inf")

    def is_available(self) -> bool:
        return self.enabled and time.monotonic() - self._last_poll <= POLL_FRESHNESS

    async def improve(self, data: ImproveInput, target: str) -> str:
        if not self.is_available():
            raise TaskConflict("Home Assistant editor AI is unavailable. Check the integration connection.")
        if self.pending is not None:
            raise TaskConflict("An editor AI request is already running. Try again when it finishes.")
        now = time.monotonic()
        if now < self._next_start:
            raise TaskConflict("Wait a few seconds before requesting another AI suggestion.")
        self._next_start = now + COOLDOWN
        job = ImproveJob(**data.model_dump(), run_id=str(uuid4()),
                         expires_at=int(time.time()) + IMPROVE_TIMEOUT, target=target)
        pending = PendingImprovement(job, asyncio.get_running_loop().create_future())
        self.pending = pending
        try:
            async with asyncio.timeout(IMPROVE_TIMEOUT):
                result = await pending.result
        except TimeoutError:
            raise TaskConflict("The editor AI request timed out. Try again.") from None
        finally:
            self.pending = None
        if not result.ok:
            messages = {
                "unavailable": "The default AI Task is unavailable. Check Home Assistant and Jarvis settings.",
                "timeout": "The editor AI request timed out. Try again.",
                "invalid_output": "The AI returned an empty, unsupported or overly long suggestion.",
                "failed": "The editor AI request failed. Check the default AI Task in Home Assistant.",
            }
            raise TaskConflict(messages.get(result.error, messages["failed"]))
        output = result.output
        if (not output or not output.strip() or len(output) > draft_limit(data.mode, output)
                or any(ord(char) < 32 and char not in "\n\r\t" for char in output)):
            raise TaskConflict("The AI returned an empty, unsupported or overly long suggestion.")
        return output

    def take(self) -> ImproveJob | None:
        self._last_poll = time.monotonic()
        pending = self.pending
        if (not self.enabled or pending is None or pending.delivered or pending.result.done()
                or pending.job.expires_at <= time.time()):
            return None
        pending.delivered = True
        return pending.job

    def finish(self, run_id: str, result: ImproveResult) -> None:
        pending = self.pending
        if (pending is None or not pending.delivered or pending.job.run_id != run_id
                or pending.result.done() or pending.job.expires_at <= time.time()):
            raise TaskConflict("Editor AI request is no longer active")
        pending.result.set_result(result)


router = APIRouter(tags=["prompts"])


@router.post("/improve", dependencies=[Depends(panel_actor)])
async def improve_prompt(request: Request):
    data = await read_json(request, ImproveInput, max_body=MAX_BODY)
    app = request.app
    async with app.state.settings_lock:
        _, settings = await to_thread(app.state.settings_store.read)
        target = settings.ai_task_entity
        if not target:
            raise TaskConflict("Choose a default AI Task in Jarvis Settings first.")
        if current_inventory(request).default_ai_task != target:
            raise TaskConflict("The default AI Task is not connected. Check Home Assistant and Jarvis settings.")
    dispatch = app.state.improve_dispatch
    return {"output": await dispatch.improve(data, target)}
