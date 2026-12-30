"""Application factory and process lifecycle."""
from contextlib import asynccontextmanager, suppress
from asyncio import CancelledError, create_task, to_thread
from ipaddress import ip_address
from hmac import compare_digest

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import initialize_database, make_engine
from .settings import Settings
from .panel import SUPERVISOR_INGRESS
from .tasks.routes import router as tasks_router, read_json
from .tasks.dispatch import SCRIPT_HANDLER, DispatchResult, ScriptDispatch
from .tasks.scheduler import TaskScheduler
from .tasks.service import TaskService, TEST_HANDLER, record_execution
from .tasks.store import TaskConflict, TaskNotFound, TaskStore

VERSION = "0.5.0"
BRIDGE_STATUS_PATH = "/api/v1/bridge/status"
NATIVE_PREFIXES = ("/api/v1/bridge/tasks", "/api/v1/bridge/dispatch")

def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _app.state.instance_id = await to_thread(initialize_database, config.data_dir)
        engine = make_engine(config.data_dir / "jarvis.db")
        _app.state.engine = engine
        try:
            store = await to_thread(TaskStore, engine)
            dispatch = ScriptDispatch(config.task_token is not None)
            _app.state.dispatch = dispatch
            scheduler = TaskScheduler(store, {TEST_HANDLER: record_execution, SCRIPT_HANDLER: dispatch.execute})
            await to_thread(store.recover, scheduler.now())
            _app.state.task_service = TaskService(store, scheduler)
            worker = create_task(scheduler.serve(recover=False))
            try:
                yield
            finally:
                worker.cancel()
                with suppress(CancelledError):
                    await worker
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
        if path == BRIDGE_STATUS_PATH or native:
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
        return {"status": "ok", "version": VERSION, "phase": "native-tasks"}

    @app.get(BRIDGE_STATUS_PATH)
    async def bridge_status() -> dict[str, str | int]:
        """Expose only basic status and a stable identity to the authenticated adapter."""
        return {"status": "ok", "version": VERSION, "api_version": 1, "instance_id": app.state.instance_id}

    @app.exception_handler(TaskNotFound)
    async def missing_task(_request: Request, _exc: TaskNotFound):
        return JSONResponse({"detail": "Task not found"}, status_code=404)

    @app.exception_handler(TaskConflict)
    async def task_conflict(_request: Request, exc: TaskConflict):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid_task(_request: Request, _exc: ValueError):
        return JSONResponse({"detail": "Invalid task definition or schedule"}, status_code=422)

    app.include_router(tasks_router, prefix="/api/v1/tasks")
    app.include_router(tasks_router, prefix="/api/v1/bridge/tasks")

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
