"""Application factory. Business endpoints are deliberately deferred."""
from contextlib import asynccontextmanager
from asyncio import to_thread
from ipaddress import ip_address
from hmac import compare_digest

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import initialize_database
from .settings import Settings

VERSION = "0.3.0"
BRIDGE_STATUS_PATH = "/api/v1/bridge/status"
SUPERVISOR_INGRESS = ip_address("172.30.32.2")

def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _app.state.instance_id = await to_thread(initialize_database, config.data_dir)
        yield

    app = FastAPI(title="Jarvis Autonomy", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def access_boundary(request: Request, call_next):
        # Use the actual peer address, never a browser-supplied forwarding header.
        try:
            peer = ip_address(request.client.host) if request.client else None
        except ValueError:
            peer = None
        allowed = peer == SUPERVISOR_INGRESS if config.mode == "ingress" else bool(peer and peer.is_loopback)
        if request.url.path == BRIDGE_STATUS_PATH:
            if config.bridge_token is None:
                return JSONResponse({"detail": "Bridge disabled"}, status_code=404, headers={"Cache-Control": "no-store"})
            supplied = request.headers.get("authorization", "")
            expected = "Bearer " + config.bridge_token
            if not supplied.isascii() or not compare_digest(supplied, expected):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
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
        return {"status": "ok", "version": VERSION, "phase": "scheduler-foundation"}

    @app.get(BRIDGE_STATUS_PATH)
    async def bridge_status() -> dict[str, str | int]:
        """Expose only basic status and a stable identity to the authenticated adapter."""
        return {"status": "ok", "version": VERSION, "api_version": 1, "instance_id": app.state.instance_id}

    if config.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=config.static_dir, html=True), name="panel")

    return app

app = create_app()
