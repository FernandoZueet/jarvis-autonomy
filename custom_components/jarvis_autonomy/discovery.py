"""Resolve app-specific connection capabilities from authenticated Supervisor discovery."""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from .api import normalize_host, validate_token
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)


class DiscoveryLookupError(Exception):
    """A safe configuration-flow error key, never a response or credential."""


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


def _select_app(messages, identity, host):
    matches = {}
    invalid = False
    for message in messages:
        if message.service != DOMAIN:
            continue
        try:
            # Support the legacy API term "addon" and the renamed "app".
            slug = getattr(message, "addon", None) or getattr(message, "app", None)
            candidate_id, data = discovery_data(slug, message.config)
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid = True
            continue
        if (identity is None or candidate_id == identity) and (host is None or data[CONF_APP_HOST] == host):
            key = (candidate_id, data[CONF_APP_HOST])
            previous = matches.get(key)
            if previous is not None and previous != data:
                raise DiscoveryLookupError("ambiguous_discovery")
            matches[key] = data
    if len(matches) == 1:
        (candidate_id, _), data = next(iter(matches.items()))
        return candidate_id, data
    if len(matches) > 1:
        raise DiscoveryLookupError("ambiguous_discovery")
    if invalid:
        raise DiscoveryLookupError("invalid_discovery_data")
    return None


async def async_find_app(hass, *, identity: str | None = None, host: str | None = None,
                         report_errors: bool = False):
    """Query only the authenticated, Home Assistant-managed Supervisor client."""
    try:
        from aiohasupervisor import SupervisorError
        from homeassistant.components.hassio.handler import get_supervisor_client
    except ImportError:
        _LOGGER.warning("Jarvis discovery: Supervisor client unavailable")
        if report_errors:
            raise DiscoveryLookupError("supervisor_unavailable") from None
        return None
    try:
        async with asyncio.timeout(10):
            messages = await get_supervisor_client(hass).discovery.list()
        result = _select_app(messages, identity, host)
        if result is None and report_errors:
            _LOGGER.warning("Jarvis discovery: no matching app published by Supervisor")
        return result
    except DiscoveryLookupError as exc:
        _LOGGER.warning("Jarvis discovery: %s", exc)
        if report_errors:
            raise
    except (SupervisorError, KeyError, RuntimeError, OSError, TimeoutError) as exc:
        _LOGGER.warning("Jarvis discovery: Supervisor lookup failed (%s)", type(exc).__name__)
        if report_errors:
            raise DiscoveryLookupError("supervisor_unavailable") from None
    return None
