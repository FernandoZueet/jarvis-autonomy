"""Resolve app-specific connection capabilities from authenticated Supervisor discovery."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from importlib import import_module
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
        if isinstance(message, Mapping):
            service = message.get("service")
            slug = message.get("addon") or message.get("app")
            config = message.get("config")
        else:
            service = getattr(message, "service", None)
            slug = getattr(message, "addon", None) or getattr(message, "app", None)
            config = getattr(message, "config", None)
        if service != DOMAIN:
            continue
        try:
            candidate_id, data = discovery_data(slug, config)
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


def _raw_messages(response):
    """Accept Supervisor's v1/v2 discovery envelopes without parsing other services."""
    if not isinstance(response, dict) or response.get("result") != "ok":
        raise ValueError("Invalid Supervisor response")
    data = response.get("data")
    messages = data.get("discovery") if isinstance(data, dict) else data
    if not isinstance(messages, list):
        raise ValueError("Invalid discovery collection")
    return messages


async def _async_list_messages(hass):
    """Use HA's own authenticated transport, without copying Core credentials."""
    handler = import_module("homeassistant.components.hassio.handler")
    # Modern Supervisor uses the same managed connection for both clients.
    # Raw discovery avoids validation failures caused by unrelated app records.
    passthrough = getattr(handler, "get_supervisor_passthrough_client", None)
    try:
        async with asyncio.timeout(5):
            if passthrough is not None:
                client = passthrough(hass)
            else:
                # Older Core versions keep the HassIO handler in hass.data.
                client = hass.data.get(getattr(handler, "DATA_COMPONENT", "hassio"))
            if client is not None:
                response = await client.send_command("/discovery", method="get", timeout=5)
                return _raw_messages(response)
    except Exception as exc:
        # This boundary handles Supervisor/library/version failures only.
        # Never log response bodies, exception messages or credentials.
        _LOGGER.warning("Jarvis discovery: Supervisor passthrough failed (%s)", type(exc).__name__)

    # Keep the typed client as a compatibility path if passthrough is absent.
    async with asyncio.timeout(5):
        return await handler.get_supervisor_client(hass).discovery.list()


async def async_find_app(hass, *, identity: str | None = None, host: str | None = None,
                         report_errors: bool = False):
    """Query only authenticated, Home Assistant-managed Supervisor discovery."""
    try:
        messages = await _async_list_messages(hass)
        result = _select_app(messages, identity, host)
        if result is None and report_errors:
            _LOGGER.warning("Jarvis discovery: no matching app published by Supervisor")
        return result
    except DiscoveryLookupError as exc:
        _LOGGER.warning("Jarvis discovery: %s", exc)
        if report_errors:
            raise
    except Exception as exc:
        # Supervisor versions use different exception types. Keep the config flow
        # recoverable and log the safe class name, never the exception payload.
        _LOGGER.warning("Jarvis discovery: Supervisor lookup failed (%s)", type(exc).__name__)
        if report_errors:
            raise DiscoveryLookupError("supervisor_unavailable") from None
    return None
