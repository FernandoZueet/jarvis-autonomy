"""Panel API for module and tool exposure; no secrets are returned."""
from asyncio import to_thread
from fastapi import APIRouter, Depends, HTTPException, Request
from typing import Annotated
from ..panel import PanelActor, panel_actor
from ..tasks.routes import read_json
from ..tasks.service import SetEnabled

router = APIRouter(prefix="/api/v1/mcp")
Actor = Annotated[PanelActor, Depends(panel_actor)]


async def state(registry):
    enabled = await to_thread(registry.policy.enabled)
    return {"configured": registry.configured, "modules": [{
        "id": module, "title": module.title(), "enabled": f"module:{module}" in enabled,
        "tools": [{"id": spec.name, "title": spec.title, "description": spec.description,
                   "enabled": spec.name in enabled, "exposed": registry.available(spec, enabled)}
                  for spec in registry.tools.values() if spec.module == module]
    } for module in dict.fromkeys(spec.module for spec in registry.tools.values())]}


@router.get("/policy")
async def get_policy(request: Request, _actor: Actor):
    return await state(request.app.state.mcp_registry)


@router.patch("/policy/{key}")
async def set_policy(key: str, request: Request, actor: Actor):
    registry = request.app.state.mcp_registry
    if key not in registry.tools and key not in {f"module:{spec.module}" for spec in registry.tools.values()}:
        raise HTTPException(404, "Unknown exposure key")
    data = await read_json(request, SetEnabled)
    keys = [key]
    if key.startswith("module:"):
        keys.extend(spec.name for spec in registry.tools.values() if spec.module == key.removeprefix("module:"))
    await to_thread(registry.policy.set_many, keys, data.enabled, actor.id)
    return await state(registry)
