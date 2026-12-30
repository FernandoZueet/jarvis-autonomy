"""Authenticated panel and native prompt endpoints."""
from asyncio import to_thread
from fastapi import APIRouter, Request, Response
from ..tasks.routes import Actor, read_json
from .models import CreatePrompt, UpdatePrompt, RenderInput, Variables, Slug

router = APIRouter(tags=["prompts"])


@router.get("")
async def list_prompts(request: Request, _actor: Actor):
    return await to_thread(request.app.state.prompt_store.list)


@router.post("", status_code=201)
async def create_prompt(request: Request, actor: Actor):
    data = await read_json(request, CreatePrompt)
    return await to_thread(request.app.state.prompt_store.create, data, actor.id)


@router.post("/preview")
async def preview(request: Request, _actor: Actor):
    data = await read_json(request, RenderInput)
    return {"output": await request.app.state.render_dispatch.render(data)}


@router.get("/{slug}")
async def get_prompt(slug: Slug, request: Request, _actor: Actor):
    return await to_thread(request.app.state.prompt_store.get, slug)


@router.put("/{slug}")
async def update_prompt(slug: Slug, request: Request, actor: Actor):
    data = await read_json(request, UpdatePrompt)
    return await to_thread(request.app.state.prompt_store.update, slug, data, actor.id)


@router.delete("/{slug}", status_code=204)
async def delete_prompt(slug: Slug, request: Request, actor: Actor):
    await to_thread(request.app.state.prompt_store.delete, slug, actor.id)
    return Response(status_code=204)


@router.get("/{slug}/revisions")
async def revisions(slug: Slug, request: Request, _actor: Actor):
    return await to_thread(request.app.state.prompt_store.revisions, slug)


@router.post("/{slug}/render")
async def render(slug: Slug, request: Request, _actor: Actor):
    data = await read_json(request, Variables)
    prompt = await to_thread(request.app.state.prompt_store.get, slug)
    return {"output": await request.app.state.render_dispatch.render(
        RenderInput(template=prompt.template, variables=data.variables))}
