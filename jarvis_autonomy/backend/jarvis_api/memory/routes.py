"""Authenticated panel and native memory endpoints."""
from asyncio import to_thread
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from ..tasks.routes import Actor, read_json
from .models import MAX_PAGE_SIZE, MemoryInput, UpdateMemory, MemoryArchive

router = APIRouter(tags=["memory"])


@router.get("")
async def list_memory(request: Request, _actor: Actor,
                      query: Annotated[str, Query(max_length=200)] = "",
                      category: Annotated[str | None, Query(max_length=64)] = None,
                      tag: Annotated[str | None, Query(max_length=32)] = None,
                      limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
                      offset: Annotated[int, Query(ge=0, le=1000)] = 0):
    return await to_thread(request.app.state.memory_store.list, query=query, category=category, tag=tag,
                           limit=limit, offset=offset)


@router.post("", status_code=201)
async def create_memory(request: Request, actor: Actor):
    return await to_thread(request.app.state.memory_store.create, await read_json(request, MemoryInput), actor.id)


@router.get("/export")
async def export_memories(request: Request, _actor: Actor):
    return await to_thread(request.app.state.memory_store.export_archive)


@router.post("/import")
async def import_memories(request: Request, actor: Actor):
    archive = await read_json(request, MemoryArchive, max_body=8 * 1024 * 1024)
    return await to_thread(request.app.state.memory_store.import_archive, archive, actor.id)


@router.get("/{memory_id}")
async def get_memory(memory_id: UUID, request: Request, _actor: Actor):
    return await to_thread(request.app.state.memory_store.get, str(memory_id))


@router.put("/{memory_id}")
async def update_memory(memory_id: UUID, request: Request, actor: Actor):
    return await to_thread(request.app.state.memory_store.update, str(memory_id), await read_json(request, UpdateMemory), actor.id)


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: UUID, request: Request, actor: Actor):
    await to_thread(request.app.state.memory_store.delete, str(memory_id), actor.id)
    return Response(status_code=204)
