"""Shared operational settings, separate from capability credentials."""
from asyncio import to_thread
import json
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import text

from .panel import PanelActor, panel_actor, task_actor
from .tasks.models import Model, ENTITY_ID_PATTERN
from .tasks.dispatch import TARGET_PATTERN
from .tasks.routes import read_json
from .tasks.store import TaskConflict

Target = Annotated[str, StringConstraints(pattern=TARGET_PATTERN)]
EntityId = Annotated[str, StringConstraints(pattern=ENTITY_ID_PATTERN)]


class OperationalSettings(Model):
    conversation_agent: str | None = Field(default=None, pattern=r"^conversation\.[a-z0-9_]{1,100}$")
    ai_task_entity: str | None = Field(default=None, pattern=r"^ai_task\.[a-z0-9_]{1,100}$")
    block_sensor: str | None = Field(default=None, pattern=r"^binary_sensor\.[a-z0-9_]{1,100}$")
    allowed_targets: list[Target] = Field(default_factory=list, max_length=100)

    @field_validator("allowed_targets", mode="before")
    @classmethod
    def migrate_legacy_targets(cls, value):
        # Accept old saved settings and native initialization without granting
        # retired destinations. SettingsPatch remains strict for new writes.
        if isinstance(value, list):
            return [item for item in value if not (isinstance(item, str) and item.startswith("ai_task."))]
        return value


class SettingsPatch(Model):
    conversation_agent: str | None = Field(default=None, pattern=r"^conversation\.[a-z0-9_]{1,100}$")
    ai_task_entity: str | None = Field(default=None, pattern=r"^ai_task\.[a-z0-9_]{1,100}$")
    block_sensor: str | None = Field(default=None, pattern=r"^binary_sensor\.[a-z0-9_]{1,100}$")
    allowed_targets: list[Target] | None = Field(default=None, max_length=100)
    revision: int | None = Field(default=None, ge=0, strict=True)


class CatalogEntity(Model):
    entity_id: EntityId
    name: str = Field(min_length=1, max_length=150)


class Catalog(Model):
    entities: list[CatalogEntity] = Field(max_length=3000)
    language: str | None = Field(default=None, max_length=35, pattern=r"^[A-Za-z0-9_-]+$")


class SettingsStore:
    def __init__(self, engine):
        self.engine = engine

    def read(self):
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT revision, settings FROM panel_settings WHERE id=1")).first()
        return self._decode(row)

    @staticmethod
    def _decode(row):
        if row:
            settings = json.loads(row.settings)
            # Deprecated legacy allowlist must never grant event access.
            settings.pop("allowed_event_entities", None)
            return row.revision, OperationalSettings.model_validate(settings)
        return 0, OperationalSettings()

    def write(self, *, initial=None, patch=None):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            revision, current = self._decode(conn.execute(text("SELECT revision, settings FROM panel_settings WHERE id=1")).first())
            if initial is not None:
                if revision:
                    return revision, current
                updated = initial
            else:
                if patch.revision is not None and patch.revision != revision:
                    raise TaskConflict("Settings changed elsewhere. Refresh and try again.")
                fields = patch.model_dump(exclude_unset=True, exclude={"revision"})
                updated = OperationalSettings.model_validate({**current.model_dump(), **fields})
            updated = updated.model_copy(update={
                "allowed_targets": sorted(set(updated.allowed_targets)),
            })
            if revision and updated == current:
                return revision, current
            revision += 1
            conn.execute(text("INSERT INTO panel_settings(id, revision, settings) VALUES(1,:revision,:settings) "
                              "ON CONFLICT(id) DO UPDATE SET revision=excluded.revision, settings=excluded.settings"),
                         {"revision": revision, "settings": updated.model_dump_json()})
            return revision, updated


router = APIRouter(tags=["settings"])
Actor = Annotated[PanelActor, Depends(task_actor)]


def serialize(result):
    revision, settings = result
    return {"configured": revision != 0, "revision": revision, **settings.model_dump(), "templates_enabled": True}


@router.get("")
async def get_settings(request: Request, _actor: Actor):
    return serialize(await to_thread(request.app.state.settings_store.read))


@router.put("")
async def initialize_settings(request: Request, _actor: Actor):
    if not getattr(request.state, "native_tasks_authenticated", False):
        raise HTTPException(403, "Only the native bridge may migrate legacy settings")
    body = await read_json(request, OperationalSettings)
    return serialize(await to_thread(request.app.state.settings_store.write, initial=body))


@router.patch("")
async def patch_settings(request: Request, _actor: Actor):
    body = await read_json(request, SettingsPatch)
    async with request.app.state.settings_lock:
        before, _ = await to_thread(request.app.state.settings_store.read)
        result = await to_thread(request.app.state.settings_store.write, patch=body)
        if result[0] != before:
            request.app.state.target_inventory = (0.0, request.app.state.target_inventory[1])
    return serialize(result)


@router.put("/entities", status_code=204)
async def publish_entities(request: Request, _actor: Actor):
    if not getattr(request.state, "native_tasks_authenticated", False):
        raise HTTPException(403, "Only the native bridge may publish entity metadata")
    catalog = await read_json(request, Catalog, max_body=1_200_000)
    request.app.state.entity_catalog = (time.monotonic(), catalog.entities)
    request.app.state.home_assistant_language = catalog.language
    return Response(status_code=204)


@router.get("/entities", dependencies=[Depends(panel_actor)])
async def list_entities(request: Request):
    timestamp, entities = request.app.state.entity_catalog
    connected = bool(timestamp and time.monotonic() - timestamp <= 150)
    return {"connected": connected, "entities": entities if connected else [], "language": request.app.state.home_assistant_language if connected else None}


class RuntimePolicy(Model):
    mcp_allow_prompts: bool = Field(strict=True)
    daily_ai_limit: int = Field(ge=0, le=1000, strict=True)


def initialize_policy(engine, config):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT mcp_allow_prompts,daily_ai_limit FROM runtime_policy WHERE id=1")).first()
    return RuntimePolicy(mcp_allow_prompts=bool(row.mcp_allow_prompts) if row else config.mcp_allow_prompts,
                         daily_ai_limit=row.daily_ai_limit if row else config.daily_ai_limit)


def save_policy(engine, body):
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO runtime_policy(id,mcp_allow_prompts,daily_ai_limit) VALUES(1,:mcp_allow_prompts,:daily_ai_limit) "
                          "ON CONFLICT(id) DO UPDATE SET mcp_allow_prompts=excluded.mcp_allow_prompts,daily_ai_limit=excluded.daily_ai_limit"), body.model_dump())


def policy_status(request):
    app = request.app
    return {**app.state.runtime_policy.model_dump(), **app.state.connection_config}


@router.get("/policy", dependencies=[Depends(panel_actor)])
async def get_runtime_policy(request: Request):
    return policy_status(request)


@router.put("/policy", dependencies=[Depends(panel_actor)])
async def set_runtime_policy(request: Request):
    body = await read_json(request, RuntimePolicy)
    async with request.app.state.policy_lock:
        await to_thread(save_policy, request.app.state.engine, body)
        request.app.state.runtime_policy = body
        request.app.state.mcp_registry.allow_prompts = body.mcp_allow_prompts
    return policy_status(request)
