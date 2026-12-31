"""Bounded memory input/output schemas."""
from typing import Annotated, Literal

from pydantic import Field, field_validator
from ..tasks.models import Model

MAX_MEMORIES = 1000
MAX_MEMORY_BYTES = 4096
MAX_PAGE_SIZE = 30
Tag = Annotated[str, Field(min_length=1, max_length=32)]


class MemoryInput(Model):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=4000)
    category: str = Field(default="", max_length=64)
    tags: list[Tag] = Field(default_factory=list, max_length=10)
    expires_at: int | None = Field(default=None, ge=1, le=253402300799, strict=True)
    mcp_enabled: bool = Field(default=False, strict=True)

    @field_validator("title", "content")
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Title and content must not be blank")
        if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
            raise ValueError("Memory text contains unsupported control characters")
        if len(value.encode()) > MAX_MEMORY_BYTES:
            raise ValueError("Memory content exceeds 4 KiB")
        return value

    @field_validator("category")
    @classmethod
    def category_normalized(cls, value):
        value = value.strip().casefold()
        if len(value) > 64 or any(ord(char) < 32 for char in value):
            raise ValueError("Invalid category")
        return value

    @field_validator("tags")
    @classmethod
    def tags_normalized(cls, value):
        result = sorted({tag.strip().casefold() for tag in value})
        if any(not tag or len(tag) > 32 or any(ord(char) < 32 for char in tag) for tag in result):
            raise ValueError("Tags must contain 1 to 32 characters")
        return result


class UpdateMemory(MemoryInput):
    revision: int = Field(ge=1, strict=True)


class Memory(MemoryInput):
    id: str
    revision: int
    owner_id: str | None = None
    created_by: str | None = None
    updated_by: str | None = None
    origin: Literal["human", "mcp"]
    created_at: int
    updated_at: int


class MemoryArchive(Model):
    version: Literal[1] = 1
    memories: list[MemoryInput] = Field(max_length=MAX_MEMORIES)
