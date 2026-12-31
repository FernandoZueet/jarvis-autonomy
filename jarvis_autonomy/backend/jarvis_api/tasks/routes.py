"""Versioned panel API. The bridge token cannot access these routes."""
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ValidationError

from ..panel import PanelActor, task_actor
from .models import Run, Task, StateEvent, StateTrigger
from .dispatch import TargetInventory
from .service import SetEnabled, TaskInput, TaskService

router = APIRouter(tags=["tasks"])
Actor = Annotated[PanelActor, Depends(task_actor)]
T = TypeVar("T", bound=BaseModel)
MAX_BODY = 32_768


def service(request: Request) -> TaskService:
    return request.app.state.task_service


Service = Annotated[TaskService, Depends(service)]


async def read_json(request: Request, cls: type[T], *, max_body: int = MAX_BODY) -> T:
    """Bound request bytes before parsing and avoid returning raw user input."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_body:
            raise HTTPException(413, "Request body too large")
        body.extend(chunk)
    try:
        return cls.model_validate_json(body)
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_context=False, include_input=False)
        raise HTTPException(422, errors) from None


@router.get("")
async def list_tasks(_actor: Actor, svc: Service,
                     limit: Annotated[int, Query(ge=1, le=200)] = 50,
                     offset: Annotated[int, Query(ge=0, le=1000)] = 0,
                     search: Annotated[str, Query(max_length=120)] = "",
                     enabled: bool | None = None, after: int | None = None, before: int | None = None,
                     sort_next: bool = False, sort_by: Literal["name", "enabled", "next_run"] | None = None,
                     direction: Literal["asc", "desc"] = "asc") -> list[Task]:
    return await svc.list(limit, offset, search=search, enabled=enabled, after=after, before=before, sort_next=sort_next, sort_by=sort_by, direction=direction)


@router.post("", status_code=201)
async def create_task(request: Request, actor: Actor, svc: Service) -> Task:
    body = await read_json(request, TaskInput)
    check_approved_entity(request, body)
    return await svc.create(body, actor)


@router.get("/upcoming")
async def upcoming_tasks(_actor: Actor, svc: Service, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    from asyncio import to_thread
    return await to_thread(svc.store.upcoming, limit)


@router.get("/targets")
async def list_targets(request: Request, _actor: Actor):
    # AI Task inventory is private to the explicit prompt-improvement bridge.
    inventory = current_inventory(request).model_dump(exclude={"default_ai_task", "event_entities"})
    inventory["targets"] = [target for target in inventory["targets"] if target.startswith("conversation.")]
    return inventory


def current_inventory(request: Request) -> TargetInventory:
    import time
    timestamp, inventory = request.app.state.target_inventory
    return inventory if timestamp and time.monotonic() - timestamp <= 120 else TargetInventory()


def check_approved_entity(request: Request, data: TaskInput) -> None:
    if isinstance(data.schedule, StateTrigger) and data.schedule.entity_id not in current_inventory(request).event_entities:
        raise HTTPException(409, "Expose this entity to Assist in Home Assistant first")



@router.get("/event-entities")
async def watched_event_entities(request: Request, _actor: Actor, svc: Service):
    """Only the native bridge needs the enabled-task subscription inventory."""
    from asyncio import to_thread
    if not getattr(request.state, "native_tasks_authenticated", False):
        raise HTTPException(403, "Event subscriptions require the Home Assistant bridge")
    return {"entity_ids": []}


@router.post("/events")
async def state_event(request: Request, _actor: Actor, svc: Service):
    """Only the approved, authenticated HA bridge may submit state transitions."""
    from asyncio import to_thread
    if not getattr(request.state, "native_tasks_authenticated", False):
        raise HTTPException(403, "State events require the Home Assistant bridge")
    event = await read_json(request, StateEvent)
    if event.entity_id not in current_inventory(request).event_entities:
        raise HTTPException(403, "Entity is not approved for event forwarding")
    queued = False
    if queued:
        svc.scheduler.wake()
    return {"queued": queued}


@router.get("/{task_id}")
async def get_task(task_id: UUID, _actor: Actor, svc: Service) -> Task:
    return await svc.get(str(task_id))


@router.put("/{task_id}")
async def edit_task(task_id: UUID, request: Request, actor: Actor, svc: Service) -> Task:
    body = await read_json(request, TaskInput)
    check_approved_entity(request, body)
    return await svc.edit(str(task_id), body, actor)


@router.patch("/{task_id}/enabled")
async def set_enabled(task_id: UUID, request: Request, actor: Actor, svc: Service) -> Task:
    return await svc.enable(str(task_id), await read_json(request, SetEnabled), actor)


@router.delete("/{task_id}", status_code=204)
async def delete_task(task_id: UUID, actor: Actor, svc: Service) -> Response:
    await svc.delete(str(task_id), actor)
    return Response(status_code=204)


@router.get("/{task_id}/runs")
async def get_history(task_id: UUID, _actor: Actor, svc: Service,
                      limit: Annotated[int, Query(ge=1, le=100)] = 50,
                      offset: Annotated[int, Query(ge=0, le=100)] = 0,
                      sort_by: Literal["started_at", "scheduled_at", "status", "finished_at"] = "started_at",
                      direction: Literal["asc", "desc"] = "desc") -> list[Run]:
    return await svc.history(str(task_id), limit, offset, sort_by=sort_by, direction=direction)


@router.post("/{task_id}/runs", status_code=201)
async def run_task(task_id: UUID, actor: Actor, svc: Service) -> Run:
    return await svc.run(str(task_id), actor)
