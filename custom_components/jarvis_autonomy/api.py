"""Asynchronous, read-only client for the app's authenticated bridge."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit
from ipaddress import ip_address
import json
import re
from uuid import UUID

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import BRIDGE_API_VERSION, BRIDGE_PORT

# Supervisor replaces underscores in app IDs with hyphens.
_INTERNAL_HOST = re.compile(r"(?:local|[a-z0-9]{8})-jarvis-autonomy")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,128}")
_MAX_RESPONSE = 4096
_STAT_COUNTS = ("active_tasks", "failed_tasks", "memory_count", "unread_news", "active_feeds", "prompt_count")
# Largest Unix timestamp representable by HA's datetime sensor (UTC year 9999).
_MAX_TIMESTAMP = 253402300799


class BridgeError(Exception):
    """The app could not provide a valid status."""


class BridgeAuthError(BridgeError):
    """The app rejected the configured token."""


class BridgeVersionError(BridgeError):
    """The app uses an incompatible bridge protocol."""


@dataclass(frozen=True, slots=True)
class BridgeStatus:
    """Validated read-only application status."""

    instance_id: str
    version: str
    api_version: int
    stats: dict[str, int | None] | None = None


def _parse_stats(raw: object) -> dict[str, int | None] | None:
    """Accept only known aggregate fields; legacy apps may omit stats.

    Invalid individual values leave that sensor unavailable, not the entire
    authenticated connection. A null next execution explicitly means no task.
    """
    if not isinstance(raw, dict):
        return None
    stats: dict[str, int | None] = {}
    for key in _STAT_COUNTS:
        value = raw.get(key)
        if type(value) is int and value >= 0:
            stats[key] = value
    if "next_execution" in raw:
        value = raw["next_execution"]
        if value is None or (type(value) is int and 0 <= value <= _MAX_TIMESTAMP):
            stats["next_execution"] = value
    return stats


def normalize_host(host: str) -> str:
    """Restrict this release to the internal Home Assistant app hostname."""
    result = host.strip().lower()
    if not _INTERNAL_HOST.fullmatch(result):
        raise ValueError("Enter the internal Jarvis Autonomy app hostname.")
    return result


def normalize_manual_url(value: str) -> str:
    """Validate an administrator-supplied standalone HTTP(S) origin."""
    value = value.strip()
    if not value or any(ord(char) <= 32 or ord(char) >= 127 for char in value):
        raise ValueError("Invalid app URL")
    implicit = "://" not in value
    parsed = urlsplit("http://" + value if implicit else value)
    host = parsed.hostname
    port = parsed.port
    if (parsed.scheme not in ("http", "https") or not host
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or "?" in value or "#" in value or "\\" in value or port == 0):
        raise ValueError("Enter an HTTP(S) app origin without credentials or path")
    try:
        address = ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", host) or ".." in host:
            raise ValueError("Invalid app hostname") from None
    else:
        if parsed.scheme == "http" and address.is_global:
            raise ValueError("Use HTTPS for public IP addresses")
        if address.version == 6:
            host = f"[{host}]"
    if implicit and port is None:
        port = BRIDGE_PORT
    return f"{parsed.scheme}://{host}" + (f":{port}" if port is not None else "")


def bridge_origin(host: str) -> str:
    """Keep Supervisor host validation separate from explicitly configured URLs."""
    if host.startswith(("http://", "https://")):
        return normalize_manual_url(host)
    return f"http://{normalize_host(host)}:{BRIDGE_PORT}"


def validate_token(token: str) -> str:
    """Accept only URL-safe, high-length bridge tokens."""
    if not _TOKEN.fullmatch(token):
        raise ValueError("Invalid bridge token format.")
    return token


class BridgeClient:
    """Use Home Assistant's shared HTTP session without taking ownership."""

    def __init__(self, session: ClientSession, host: str, token: str) -> None:
        self._session = session
        self._url = f"{bridge_origin(host)}/api/v1/bridge/status"
        self._token = validate_token(token)

    async def async_get_status(self) -> BridgeStatus:
        """Fetch status without forwarding credentials across redirects."""
        try:
            async with self._session.get(
                self._url,
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=ClientTimeout(total=10),
                allow_redirects=False,
            ) as response:
                if response.status == 401:
                    raise BridgeAuthError("The app rejected the bridge token.")
                if response.status != 200:
                    raise BridgeError("The app did not return a successful status.")
                payload = bytearray()
                async for chunk in response.content.iter_chunked(1024):
                    if len(payload) + len(chunk) > _MAX_RESPONSE:
                        raise BridgeError("The bridge response exceeded its size limit.")
                    payload.extend(chunk)
                data = json.loads(payload)
        except (ClientError, TimeoutError, ValueError) as exc:
            raise BridgeError("Unable to read the app status.") from exc

        if not isinstance(data, dict) or data.get("status") != "ok":
            raise BridgeError("Invalid bridge response.")
        if type(data.get("api_version")) is not int or data["api_version"] != BRIDGE_API_VERSION:
            raise BridgeVersionError("Incompatible bridge protocol.")
        try:
            instance_id = str(UUID(data["instance_id"]))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise BridgeError("Invalid application identity.") from exc
        version = data.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,40}", version):
            raise BridgeError("Invalid application version.")
        return BridgeStatus(instance_id, version, BRIDGE_API_VERSION, _parse_stats(data.get("stats")))


class TaskBridgeClient:
    """Separate native task capability; never use the read-only status token."""

    def __init__(self, session: ClientSession, host: str, token: str, instance_id: str) -> None:
        self._session = session
        self._base = f"{bridge_origin(host)}/api/v1/bridge/"
        self._token = validate_token(token)
        self._instance_id = str(UUID(instance_id))

    async def async_request(self, method: str, path: str, body: dict | None = None) -> dict | list | None:
        """Use only fixed bridge routes constructed by the integration."""
        limit = 6 * 1024 * 1024 if method == "GET" and path.partition("?")[0] == "prompt-entities" else 262_144
        try:
            async with self._session.request(
                method, self._base + path, json=body,
                headers={"Authorization": f"Bearer {self._token}", "X-Jarvis-Instance": self._instance_id},
                timeout=ClientTimeout(total=70 if method == "POST" and path.endswith("/runs") else 25 if method == "POST" and path.endswith("/render") else 10),
                allow_redirects=False,
            ) as response:
                if response.status == 204:
                    return None
                if response.status == 401:
                    raise BridgeAuthError("The app rejected the task token.")
                if response.status not in (200, 201):
                    raise BridgeError(f"Task bridge request rejected (HTTP {response.status}).")
                data = bytearray()
                async for chunk in response.content.iter_chunked(4096):
                    if len(data) + len(chunk) > limit:
                        raise BridgeError("Task bridge response too large.")
                    data.extend(chunk)
                result = json.loads(data)
                if not isinstance(result, (dict, list)):
                    raise BridgeError("Invalid task bridge response.")
                return result
        except (ClientError, TimeoutError, ValueError) as exc:
            raise BridgeError("Task bridge unavailable.") from exc
