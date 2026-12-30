"""Shared panel identity and request policy; authentication is delegated to Ingress."""
from dataclasses import dataclass
from ipaddress import ip_address
from re import fullmatch
from uuid import uuid4

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.engine import Engine

SUPERVISOR_INGRESS = ip_address("172.30.32.2")
PANEL_HEADER = "X-Jarvis-Panel"


@dataclass(frozen=True, slots=True)
class PanelActor:
    id: str
    can_manage_scripts: bool = False


def panel_actor(request: Request) -> PanelActor:
    """Resolve the authenticated principal only after verifying the transport."""
    mode = request.app.state.mode
    try:
        peer = ip_address(request.client.host) if request.client else None
    except ValueError:
        peer = None
    if mode == "development":
        if not peer or not peer.is_loopback:
            raise HTTPException(403, "Forbidden")
        subject, display = "development:local", "Local development"
    else:
        if peer != SUPERVISOR_INGRESS:
            raise HTTPException(403, "Forbidden")
        remote = request.headers.get("x-remote-user-id", "")
        if not fullmatch(r"[A-Za-z0-9_-]{1,128}", remote):
            raise HTTPException(401, "Home Assistant user identity unavailable. Reopen the app from Home Assistant.")
        subject = "ha:" + remote
        display = request.headers.get("x-remote-user-display-name", "").strip()[:120] or "Home Assistant user"
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        # Cross-origin HTML forms cannot set this header; no CORS is enabled.
        if request.headers.get(PANEL_HEADER) != "1" or request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Panel request required")
    return PanelActor(_resolve_user(request.app.state.engine, subject, display))


def _resolve_user(engine: Engine, subject: str, display: str) -> str:
    # Read the common path without acquiring a SQLite writer lock.
    query = text("SELECT id, enabled FROM users WHERE external_subject=:subject")
    with engine.connect() as conn:
        row = conn.execute(query, {"subject": subject}).first()
    if row is not None:
        if not row.enabled:
            raise HTTPException(403, "User is disabled")
        return str(row.id)
    # Existing identity rows are preserved. This does not grant an admin role.
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users(id, external_subject, display_name) "
                          "VALUES(:id,:subject,:display) ON CONFLICT(external_subject) DO NOTHING"),
                     {"id": str(uuid4()), "subject": subject, "display": display})
        row = conn.execute(query, {"subject": subject}).one()
        if not row.enabled:
            raise HTTPException(403, "User is disabled")
        return str(row.id)


def task_actor(request: Request) -> PanelActor:
    """Native capability is established only by the authenticated bridge boundary."""
    if getattr(request.state, "native_tasks_authenticated", False):
        return PanelActor(_resolve_user(request.app.state.engine, "bridge:tasks",
                                        "Home Assistant task integration"), can_manage_scripts=True)
    return panel_actor(request)
