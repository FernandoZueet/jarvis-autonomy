"""Application factory and process lifecycle."""
from contextlib import asynccontextmanager, suppress
from asyncio import CancelledError, create_task, to_thread
from ipaddress import ip_address
from sqlalchemy import text
from starlette.routing import Route
from hmac import compare_digest

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import initialize_database, make_engine
from .settings import Settings
from .panel import SUPERVISOR_INGRESS, PanelActor, _resolve_user
from .tasks.routes import router as tasks_router, read_json
from .tasks.dispatch import PROMPT_HANDLER, DispatchResult, PromptDispatch, TargetInventory, RenderDispatch
from .tasks.scheduler import TaskScheduler
from .tasks.service import TaskService, TEST_HANDLER, record_execution
from .tasks.store import TaskConflict, TaskNotFound, TaskStore
from .prompts.store import PromptStore
from .prompts.routes import router as prompts_router
from .mcp_tools.policy import ExposurePolicy
from .mcp_tools.registry import ToolRegistry
from .mcp_tools.routes import router as mcp_router
from .mcp_tools.transport import MCPTransport, make_manager, valid_host
from .mcp_tools.discovery import publish_discovery

VERSION = "0.8.0"
BRIDGE_STATUS_PATH = "/api/v1/bridge/status"
NATIVE_PREFIXES = ("/api/v1/bridge/tasks", "/api/v1/bridge/dispatch", "/api/v1/bridge/prompts", "/api/v1/bridge/render")

def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _app.state.instance_id = await to_thread(initialize_database, config.data_dir)
        engine = make_engine(config.data_dir / "jarvis.db")
        _app.state.engine = engine
        try:
            store = await to_thread(TaskStore, engine)
            dispatch = PromptDispatch(config.task_token is not None)
            _app.state.dispatch = dispatch
            prompt_store = PromptStore(store)
            _app.state.prompt_store = prompt_store
            renderer = RenderDispatch(config.task_token is not None)
            _app.state.render_dispatch = renderer
            _app.state.target_inventory = (0.0, TargetInventory())
            def resolve_mcp():
                with engine.connect() as conn:
                    row = conn.execute(text("SELECT id, enabled FROM users WHERE external_subject='mcp:tasks'")).first()
                if row:
                    return str(row.id), bool(row.enabled and config.mcp_token)
                if config.mcp_token:
                    return _resolve_user(engine, "mcp:tasks", "Jarvis MCP"), True
                return None, False
            mcp_id, mcp_configured = await to_thread(resolve_mcp)

            async def execute_prompt(task, run):
                if mcp_id is not None and task.owner_id == mcp_id:
                    if not mcp_configured or not config.mcp_allow_prompts:
                        raise TaskConflict("MCP prompt authorization revoked")
                template = None
                if slug := task.definition.payload.get("prompt_slug"):
                    prompt = await to_thread(prompt_store.get, slug)
                    if task.owner_id == mcp_id and mcp_id is not None and not prompt.mcp_enabled:
                        raise TaskConflict("MCP access to saved prompt revoked")
                    if not renderer.is_available():
                        raise TaskConflict("Template renderer unavailable")
                    template = prompt.template
                return await dispatch.execute(task, run, template)

            scheduler = TaskScheduler(store, {TEST_HANDLER: record_execution, PROMPT_HANDLER: execute_prompt})
            await to_thread(store.recover, scheduler.now())
            _app.state.task_service = TaskService(store, scheduler)
            registry = ToolRegistry(ExposurePolicy(engine), _app.state.task_service,
                PanelActor(mcp_id or ""), config.mcp_allow_prompts, mcp_configured, prompt_store, renderer)
            _app.state.mcp_registry = registry
            manager = make_manager(registry, VERSION)
            _app.state.mcp_manager = manager
            async with manager.run():
                worker = create_task(scheduler.serve(recover=False))
                discovery = create_task(to_thread(publish_discovery, config.data_dir,
                    config.mcp_token if mcp_configured else None)) if config.mode == "ingress" else None
                try:
                    yield
                finally:
                    worker.cancel()
                    with suppress(CancelledError):
                        await worker
                    if discovery:
                        await discovery
        finally:
            await to_thread(engine.dispose)

    app = FastAPI(title="Jarvis Autonomy", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.mode = config.mode

    @app.middleware("http")
    async def access_boundary(request: Request, call_next):
        # Use the actual peer address, never a browser-supplied forwarding header.
        try:
            peer = ip_address(request.client.host) if request.client else None
        except ValueError:
            peer = None
        allowed = peer == SUPERVISOR_INGRESS if config.mode == "ingress" else bool(peer and peer.is_loopback)
        path = request.url.path
        native = any(path == prefix or path.startswith(prefix + "/") for prefix in NATIVE_PREFIXES)
        if path == "/mcp":
            if not config.mcp_token:
                return JSONResponse({"detail": "MCP disabled"}, status_code=404)
            if request.headers.getlist("origin") or len(request.headers.getlist("host")) != 1 or not valid_host(request.headers.get("host", ""), config.mode):
                return JSONResponse({"detail": "Forbidden MCP origin or host"}, status_code=403)
            supplied = request.headers.get("authorization", "")
            if not supplied.isascii() or not compare_digest(supplied, "Bearer " + config.mcp_token):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401,
                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
        elif path == BRIDGE_STATUS_PATH or native:
            token = config.task_token if native else config.bridge_token
            if token is None:
                return JSONResponse({"detail": "Bridge disabled"}, status_code=404, headers={"Cache-Control": "no-store"})
            supplied = request.headers.get("authorization", "")
            if not supplied.isascii() or not compare_digest(supplied, "Bearer " + token):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
            if native:
                if request.headers.get("x-jarvis-instance") != app.state.instance_id:
                    return JSONResponse({"detail": "Installation identity mismatch"}, status_code=403)
                request.state.native_tasks_authenticated = True
        elif not allowed:
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        # Ingress embeds this page in the authenticated Home Assistant frontend.
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'"
        return response

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION, "phase": "prompts"}

    @app.get(BRIDGE_STATUS_PATH)
    async def bridge_status() -> dict[str, str | int]:
        """Expose only basic status and a stable identity to the authenticated adapter."""
        return {"status": "ok", "version": VERSION, "api_version": 1, "instance_id": app.state.instance_id}

    @app.exception_handler(TaskNotFound)
    async def missing_task(_request: Request, _exc: TaskNotFound):
        return JSONResponse({"detail": "Resource not found"}, status_code=404)

    @app.exception_handler(TaskConflict)
    async def task_conflict(_request: Request, exc: TaskConflict):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid_task(_request: Request, _exc: ValueError):
        return JSONResponse({"detail": "Invalid task definition or schedule"}, status_code=422)

    app.include_router(mcp_router)
    app.router.routes.append(Route("/mcp", MCPTransport(), methods=["POST", "GET", "DELETE"]))
    app.include_router(tasks_router, prefix="/api/v1/tasks")
    app.include_router(tasks_router, prefix="/api/v1/bridge/tasks")

    app.include_router(prompts_router, prefix="/api/v1/prompts")
    app.include_router(prompts_router, prefix="/api/v1/bridge/prompts")

    @app.post("/api/v1/bridge/render/next")
    async def next_render():
        job = app.state.render_dispatch.take()
        return job if job is not None else Response(status_code=204)

    @app.post("/api/v1/bridge/render/{run_id}/result", status_code=204)
    async def finish_render(run_id: str, request: Request):
        app.state.render_dispatch.finish(run_id, await read_json(request, DispatchResult))
        return Response(status_code=204)

    @app.put("/api/v1/bridge/dispatch/targets", status_code=204)
    async def update_targets(request: Request):
        import time
        inventory = await read_json(request, TargetInventory)
        app.state.target_inventory = (time.monotonic(), inventory)
        app.state.render_dispatch.mark_available(inventory.templates_enabled)
        return Response(status_code=204)

    @app.post("/api/v1/bridge/dispatch/next")
    async def next_dispatch():
        job = app.state.dispatch.take()
        if job is None:
            return Response(status_code=204)
        return job

    @app.post("/api/v1/bridge/dispatch/{run_id}/result", status_code=204)
    async def finish_dispatch(run_id: str, request: Request):
        app.state.dispatch.finish(run_id, await read_json(request, DispatchResult))
        return Response(status_code=204)

    if config.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=config.static_dir, html=True), name="panel")

    return app

app = create_app()
