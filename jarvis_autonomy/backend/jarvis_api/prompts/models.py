"""Validation shared by prompt CRUD, tasks and rendering."""
import json
from typing import Annotated

from pydantic import Field, JsonValue, field_validator
from ..tasks.models import Model

SLUG_PATTERN = r"^[a-z][a-z0-9_]{0,99}$"
MAX_TEMPLATE = 8000
MAX_RENDERED = 3000
Slug = Annotated[str, Field(pattern=SLUG_PATTERN)]


def bound_variables(value):
    if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > 4096:
        raise ValueError("Variables exceed 4 KiB")
    return value


class Variables(Model):
    variables: dict[str, JsonValue] = Field(default_factory=dict, max_length=32)

    @field_validator("variables")
    @classmethod
    def bounded_variables(cls, value):
        return bound_variables(value)


class RenderInput(Variables):
    template: str = Field(min_length=1, max_length=MAX_TEMPLATE)

    @field_validator("template")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Template cannot be blank")
        return value


class PromptInput(Model):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    template: str = Field(min_length=1, max_length=MAX_TEMPLATE)
    mcp_enabled: bool = Field(default=False, strict=True)
    default_variables: dict[str, JsonValue] = Field(default_factory=dict, max_length=32)

    @field_validator("default_variables")
    @classmethod
    def bounded_defaults(cls, value):
        return bound_variables(value)

    @field_validator("name", "template")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Name and template must not be blank")
        return value


class CreatePrompt(PromptInput):
    slug: Slug


class UpdatePrompt(PromptInput):
    revision: int = Field(ge=1, strict=True)


class Prompt(PromptInput):
    slug: Slug
    revision: int
    owner_id: str | None = None
    created_at: int
    updated_at: int


class PromptRevision(Model):
    slug: Slug
    revision: int
    name: str
    description: str
    template: str
    default_variables: dict[str, JsonValue] = Field(default_factory=dict, max_length=32)
    created_at: int
    created_by: str | None = None
