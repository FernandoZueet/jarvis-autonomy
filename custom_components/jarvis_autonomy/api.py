"""Asynchronous, read-only client for the app's authenticated bridge."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from uuid import UUID

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import BRIDGE_API_VERSION, BRIDGE_PORT

# Supervisor replaces underscores in app IDs with hyphens.
_INTERNAL_HOST = re.compile(r"(?:local|[a-z0-9]{8})-jarvis-autonomy")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,128}")
_MAX_RESPONSE = 4096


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


def normalize_host(host: str) -> str:
    """Restrict this release to the internal Home Assistant app hostname."""
    result = host.strip().lower()
    if not _INTERNAL_HOST.fullmatch(result):
        raise ValueError("Enter the internal Jarvis Autonomy app hostname.")
    return result


def validate_token(token: str) -> str:
    """Accept only URL-safe, high-length bridge tokens."""
    if not _TOKEN.fullmatch(token):
        raise ValueError("Invalid bridge token format.")
    return token


class BridgeClient:
    """Use Home Assistant's shared HTTP session without taking ownership."""

    def __init__(self, session: ClientSession, host: str, token: str) -> None:
        self._session = session
        self._url = f"http://{normalize_host(host)}:{BRIDGE_PORT}/api/v1/bridge/status"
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
        return BridgeStatus(instance_id, version, BRIDGE_API_VERSION)
