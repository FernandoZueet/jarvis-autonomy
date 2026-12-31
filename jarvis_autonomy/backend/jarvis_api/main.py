"""Application factory and process lifecycle."""
from contextlib import asynccontextmanager, suppress
from asyncio import CancelledError, Lock, create_task, sleep, to_thread
from ipaddress import ip_address
from sqlalchemy import text
from starlette.routing import Route
from hmac import compare_digest
from secrets import token_urlsafe

from fastapi import FastAPI, Request, Response, Depends, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import initialize_database, make_engine
from .settings import Settings
from .credentials import provision_credentials
from .panel import SUPERVISOR_INGRESS, PanelActor, _resolve_user, panel_actor
from .tasks.routes import router as tasks_router, read_json
from .tasks.dispatch import PROMPT_HANDLER, DispatchResult, PromptDispatch, TargetInventory, RenderDispatch
from .tasks.scheduler import TaskScheduler
from .tasks.service import TaskService, TEST_HANDLER, record_execution
from .tasks.store import TaskConflict, TaskNotFound, TaskStore
from .prompts.store import PromptStore
from .prompts.routes import router as prompts_router
from .prompts.improve import ImproveDispatch, ImproveResult, MAX_BODY as IMPROVE_MAX_BODY, router as improve_router
from .memory.store import MemoryStore
from .memory.routes import router as memory_router
from .news.store import NewsStore
from .news.service import NewsService
from .news.routes import router as news_router
from .quota import reserve_dispatch
from .panel_settings import SettingsStore, initialize_policy, router as settings_router
from .stats import collect_stats
from .mcp_tools.policy import ExposurePolicy
from .mcp_tools.registry import ToolRegistry
from .mcp_tools.routes import router as mcp_router
from .mcp_tools.transport import MCPTransport, make_manager, valid_host
from .mcp_tools.discovery import publish_discovery, publish_native_discovery, supervisor_available

VERSION = "0.14.0"
BRIDGE_STATUS_PATH = "/api/v1/bridge/status"
NATIVE_PREFIXES = ("/api/v1/bridge/tasks", "/api/v1/bridge/dispatch", "/api/v1/bridge/prompts", "/api/v1/bridge/prompt-entities", "/api/v1/bridge/render", "/api/v1/bridge/improve", "/api/v1/bridge/memory", "/api/v1/bridge/news", "/api/v1/bridge/stats", "/api/v1/bridge/settings")

def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal config
        config = await to_thread(provision_credentials, config)
        _app.state.instance_id = await to_thread(initialize_database, config.data_dir)
        engine = make_engine(config.data_dir / "jarvis.db")
        _app.state.engine = engine
        _app.state.settings_store = SettingsStore(engine)
        _app.state.settings_lock = Lock()
        _app.state.policy_lock = Lock()
        _app.state.entity_catalog = (0.0, [])
        _app.state.home_assistant_language = None
        _app.state.runtime_policy = await to_thread(initialize_policy, engine, config)
        _app.state.connection_config = {"bridge_configured": bool(config.status_tokens),
            "task_configured": bool(config.task_token), "mcp_configured": bool(config.mcp_token)}
        try:
            store = await to_thread(TaskStore, engine)
            dispatch = PromptDispatch(config.task_token is not None)
            _app.state.dispatch = dispatch
            prompt_store = PromptStore(store)
            _app.state.prompt_store = prompt_store
            memory_store = MemoryStore(store)
            _app.state.memory_store = memory_store
            news = NewsService(NewsStore(store))
            _app.state.news = news
            renderer = RenderDispatch(config.task_token is not None)
            _app.state.render_dispatch = renderer
            _app.state.improve_dispatch = ImproveDispatch(config.task_token is not None)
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
                    if not mcp_configured or not _app.state.runtime_policy.mcp_allow_prompts:
                        raise TaskConflict("MCP prompt authorization revoked")
                template = None
                if slug := task.definition.payload.get("prompt_slug"):
                    if not renderer.is_available():
                        raise TaskConflict("Template renderer unavailable")
                    render_data = await to_thread(prompt_store.render_input, slug,
                        task.definition.payload.get("variables", {}),
                        mcp_only=(mcp_id is not None and task.owner_id == mcp_id))
                    template = render_data.template
                    task = task.model_copy(update={"definition": task.definition.model_copy(update={
                        "payload": {**task.definition.payload, "variables": render_data.variables}})})
                elif any(marker in (task.definition.payload.get("prompt") or "") for marker in ("{{", "{%", "{#")):
                    # MCP-generated text cannot introduce arbitrary executable templates.
                    if mcp_id is not None and task.owner_id == mcp_id:
                        raise TaskConflict("MCP tasks must use a shared saved prompt for Jinja rendering")
                    if not renderer.is_available():
                        raise TaskConflict("Template renderer unavailable")
                    template = task.definition.payload["prompt"]
                if not config.task_token:
                    raise TaskConflict("Task bridge disabled")
                await to_thread(reserve_dispatch, store, run.id, _app.state.runtime_policy.daily_ai_limit)
                return await dispatch.execute(task, run, template)

            scheduler = TaskScheduler(store, {TEST_HANDLER: record_execution, PROMPT_HANDLER: execute_prompt})
            await to_thread(store.recover, scheduler.now())
            _app.state.task_service = TaskService(store, scheduler)
            registry = ToolRegistry(ExposurePolicy(engine), _app.state.task_service,
                PanelActor(mcp_id or ""), _app.state.runtime_policy.mcp_allow_prompts, mcp_configured, prompt_store, renderer,
                memory_store, news.store, lambda: _app.state.target_inventory)
            _app.state.mcp_registry = registry
            manager = make_manager(registry, VERSION)
            _app.state.mcp_manager = manager
            async with manager.run():
                worker = create_task(scheduler.serve(recover=False))
                news_worker = create_task(news.serve())
                async def discover(publish, *args):
                    # Bounded retries let the Supervisor finish bringing the app online.
                    for delay in (0, 5, 15, 30, 60):
                        if delay:
                            await sleep(delay)
                        if await to_thread(publish, *args):
                            return

                discovery = create_task(discover(publish_discovery, config.data_dir,
                    config.mcp_token if mcp_configured else None)) if config.mode == "ingress" and supervisor_available() else None
                native_discovery = create_task(discover(publish_native_discovery, config.data_dir,
                    config.bridge_token, config.task_token, _app.state.instance_id)) if config.automatic_credentials else None
                try:
                    yield
                finally:
                    worker.cancel()
                    news_worker.cancel()
                    for background in (worker, news_worker):
                        with suppress(CancelledError):
                            await background
                    for discovery_task in (discovery, native_discovery):
                        if discovery_task:
                            discovery_task.cancel()
                            with suppress(CancelledError):
                                await discovery_task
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
            tokens = (config.task_token,) if native and config.task_token else (() if native else config.status_tokens)
            if not tokens:
                return JSONResponse({"detail": "Bridge disabled"}, status_code=404, headers={"Cache-Control": "no-store"})
            supplied = request.headers.get("authorization", "")
            if not supplied.isascii() or not any(compare_digest(supplied, "Bearer " + token) for token in tokens):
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
        style_src = "'self'"
        if nonce := getattr(request.state, "editor_style_nonce", None):
            style_src += f" 'nonce-{nonce}'"
        response.headers["Content-Security-Policy"] = f"default-src 'self'; script-src 'self'; style-src {style_src}; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'"
        return response

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION, "phase": "autonomy"}

    @app.get(BRIDGE_STATUS_PATH)
    async def bridge_status() -> dict:
        """Expose basic status and identity to the status or native integration credential."""
        return {"status": "ok", "version": VERSION, "api_version": 1, "instance_id": app.state.instance_id,
                "stats": await to_thread(collect_stats, app.state.engine)}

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
    app.include_router(settings_router, prefix="/api/v1/settings")
    app.include_router(settings_router, prefix="/api/v1/bridge/settings")
    app.router.routes.append(Route("/mcp", MCPTransport(), methods=["POST", "GET", "DELETE"]))
    app.include_router(tasks_router, prefix="/api/v1/tasks")
    app.include_router(tasks_router, prefix="/api/v1/bridge/tasks")

    app.include_router(improve_router, prefix="/api/v1/prompts")
    app.include_router(prompts_router, prefix="/api/v1/prompts")
    app.include_router(prompts_router, prefix="/api/v1/bridge/prompts")
    for module_router, module in ((memory_router, "memory"), (news_router, "news")):
        app.include_router(module_router, prefix=f"/api/v1/{module}")
        app.include_router(module_router, prefix=f"/api/v1/bridge/{module}")

    @app.get("/api/v1/bridge/prompt-entities")
    async def prompt_entities(revision: str | None = Query(default=None, pattern=r"^[a-f0-9]{64}$")):
        return await to_thread(app.state.prompt_store.entity_snapshot, revision)

    @app.get("/api/v1/stats", dependencies=[Depends(panel_actor)])
    @app.get("/api/v1/bridge/stats")
    async def bridge_stats():
        return await to_thread(collect_stats, app.state.engine)

    @app.post("/api/v1/bridge/render/next")
    async def next_render():
        job = app.state.render_dispatch.take()
        return job if job is not None else Response(status_code=204)

    @app.post("/api/v1/bridge/render/{run_id}/result", status_code=204)
    async def finish_render(run_id: str, request: Request):
        app.state.render_dispatch.finish(run_id, await read_json(request, DispatchResult))
        return Response(status_code=204)

    @app.post("/api/v1/bridge/improve/next")
    async def next_improve():
        job = app.state.improve_dispatch.take()
        return job if job is not None else Response(status_code=204)

    @app.post("/api/v1/bridge/improve/{run_id}/result", status_code=204)
    async def finish_improve(run_id: str, request: Request):
        app.state.improve_dispatch.finish(run_id, await read_json(request, ImproveResult, max_body=IMPROVE_MAX_BODY))
        return Response(status_code=204)

    @app.put("/api/v1/bridge/dispatch/targets", status_code=204)
    async def update_targets(request: Request):
        import time
        inventory = await read_json(request, TargetInventory, max_body=500_000)
        async with app.state.settings_lock:
            revision, settings = await to_thread(app.state.settings_store.read)
            if revision:
                approved = set(settings.allowed_targets) | {settings.conversation_agent}
                inventory = inventory.model_copy(update={
                    "default_agent": settings.conversation_agent if inventory.default_agent == settings.conversation_agent else None,
                    "default_ai_task": settings.ai_task_entity if inventory.default_ai_task == settings.ai_task_entity else None,
                    "targets": [target for target in inventory.targets if target in approved],
                })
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
        index = config.static_dir / "index.html"
        if index.is_file():
            panel_html = index.read_text(encoding="utf-8")

            @app.get("/", include_in_schema=False)
            @app.get("/index.html", include_in_schema=False)
            async def panel_index(request: Request):
                # CodeMirror injects generated styles; authorize only those styles
                # with a per-document nonce, never relax script-src or unsafe-inline.
                nonce = token_urlsafe(24)
                request.state.editor_style_nonce = nonce
                return HTMLResponse(panel_html.replace(
                    '<meta name="jarvis-editor-nonce" content="">',
                    f'<meta name="jarvis-editor-nonce" content="{nonce}">', 1))

        app.mount("/", StaticFiles(directory=config.static_dir, html=True), name="panel")

    return app

app = create_app()
