"""Feed and article input validation."""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from ..tasks.models import Model
from .fetch import validate_url


class FeedInput(Model):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)
    interval_minutes: int = Field(default=30, ge=5, le=1440, strict=True)
    retention_days: int = Field(default=30, ge=1, le=90, strict=True)
    daily_cleanup: bool = Field(default=False, strict=True)
    daily_cleanup_timezone: str | None = Field(default=None, max_length=100)
    enabled: bool = Field(default=True, strict=True)
    mcp_enabled: bool = Field(default=False, strict=True)

    @field_validator("daily_cleanup_timezone")
    @classmethod
    def validate_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError("Unknown IANA timezone") from exc
        return value

    @field_validator("name")
    @classmethod
    def trim_name(cls, value):
        if not value.strip():
            raise ValueError("Feed name cannot be blank")
        return value.strip()

    @field_validator("url")
    @classmethod
    def public_url(cls, value):
        return validate_url(value).url


class ArticleFlags(Model):
    read: bool | None = Field(default=None, strict=True)
    favorite: bool | None = Field(default=None, strict=True)

    @model_validator(mode="after")
    def at_least_one(self):
        if self.read is None and self.favorite is None:
            raise ValueError("At least one flag must be provided")
        return self


class OPMLInput(Model):
    opml: str = Field(min_length=1, max_length=24576)
