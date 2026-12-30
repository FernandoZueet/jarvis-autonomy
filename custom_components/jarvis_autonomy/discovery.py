"""Resolve app-specific connection capabilities from authenticated Supervisor discovery."""
from __future__ import annotations

from uuid import UUID

from .api import normalize_host, validate_token
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, DOMAIN


def discovery_data(slug: str, config: dict) -> tuple[str, dict]:
    host = normalize_host(config["host"])
    if slug.replace("_", "-") != host:
        raise ValueError("Discovery host mismatch")
    bridge = validate_token(config["bridge_token"])
    task = validate_token(config["task_token"])
    if bridge == task:
        raise ValueError("Discovery capabilities must differ")
    identity = str(UUID(config["instance_id"]))
    return identity, {CONF_APP_HOST: host, CONF_BRIDGE_TOKEN: bridge, CONF_TASK_TOKEN: task}


async def async_find_app(hass, *, identity: str | None = None, host: str | None = None):
    """Do not accept discovery from arbitrary network peers."""
    try:
        from aiohasupervisor import SupervisorError
        from homeassistant.components.hassio.handler import get_supervisor_client
    except ImportError:
        return None
    try:
        messages = await get_supervisor_client(hass).discovery.list()
    except (SupervisorError, KeyError, RuntimeError, OSError, TimeoutError):
        return None
    matches = []
    for message in messages:
        if message.service != DOMAIN:
            continue
        try:
            candidate_id, data = discovery_data(message.addon, message.config)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if (identity is None or candidate_id == identity) and (host is None or data[CONF_APP_HOST] == host):
            matches.append((candidate_id, data))
    # Never silently choose between separate installations.
    return matches[0] if len(matches) == 1 else None
