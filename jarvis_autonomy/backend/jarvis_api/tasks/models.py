"""Validated definitions and timezone-aware schedule calculation."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter, CroniterError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Once(Model):
    kind: Literal["once"] = "once"
    at: AwareDatetime

    def next_after(self, epoch: int) -> int | None:
        # Round up rather than fire before a requested fractional second.
        import math
        value = math.ceil(self.at.timestamp())
        return value if value > epoch else None


class Interval(Model):
    kind: Literal["interval"] = "interval"
    seconds: int = Field(ge=60, le=31_536_000, strict=True)

    def next_after(self, epoch: int) -> int:
        return epoch + self.seconds


class Cron(Model):
    kind: Literal["cron"] = "cron"
    expression: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="UTC", max_length=100)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value

    @field_validator("expression")
    @classmethod
    def validate_expression(cls, value: str) -> str:
        value = " ".join(value.split())
        # Standard five-field CRON only: no random/hash, seconds or extensions.
        import re
        if len(value.split()) != 5 or not re.fullmatch(r"[0-9*/ ,\-]+", value):
            raise ValueError("Expected a numeric five-field cron expression")
        if not croniter.is_valid(value):
            raise ValueError("Invalid cron expression")
        return value

    def next_after(self, epoch: int) -> int:
        try:
            value = croniter(self.expression, datetime.fromtimestamp(epoch, UTC).astimezone(
                ZoneInfo(self.timezone)), max_years_between_matches=8).get_next(datetime)
        except CroniterError as exc:
            raise ValueError("No matching cron occurrence within eight years") from exc
        result = int(value.timestamp())
        if result <= epoch:
            raise ValueError("Cron occurrence must advance time")
        return result


Schedule = Annotated[Once | Interval | Cron, Field(discriminator="kind")]


class TaskDefinition(Model):
    name: str = Field(min_length=1, max_length=120)
    schedule: Schedule
    handler: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,79}$")
    payload: dict[str, JsonValue] = Field(default_factory=dict)
    misfire: Literal["skip", "run_once"] = "skip"
    timeout_seconds: int = Field(default=30, ge=1, le=120, strict=True)

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name cannot be blank")
        return value.strip()

    @model_validator(mode="after")
    def bound_payload(self):
        import json
        if len(json.dumps(self.payload, allow_nan=False, ensure_ascii=False).encode()) > 16_384:
            raise ValueError("Payload exceeds 16 KiB")
        return self


class Task(Model):
    id: str
    owner_id: str | None = None
    created_by: str | None = None
    updated_by: str | None = None
    definition: TaskDefinition
    enabled: bool
    next_run: int | None
    created_at: int
    updated_at: int


class Run(Model):
    id: str
    task_id: str
    scheduled_at: int | None
    started_at: int
    finished_at: int | None
    status: Literal["running", "succeeded", "failed", "skipped", "interrupted", "timed_out"]
    detail: str | None
    output: str | None = None
