"""Publish app-scoped capabilities to Supervisor, never to an unauthenticated peer."""
import http.client
import json
import logging
import os
from pathlib import Path
import socket
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from uuid import UUID

from .transport import valid_host

_LOG = logging.getLogger(__name__)
_MAX_RESPONSE = 16_384


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UnixConnection(http.client.HTTPConnection):
    """The mounted Supervisor socket identifies the app without a bearer token."""
    def __init__(self, path: str):
        super().__init__("supervisor", timeout=5)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def supervisor_available() -> bool:
    return bool(os.environ.get("SUPERVISOR_SOCKET") or os.environ.get("SUPERVISOR_TOKEN"))


def _decode(raw: bytes) -> dict:
    if len(raw) > _MAX_RESPONSE:
        raise ValueError("Supervisor response too large")
    data = json.loads(raw) if raw else {}
    if not isinstance(data, dict):
        raise ValueError("Invalid Supervisor response")
    return data


def _request(method: str, suffix: str = "", data=None):
    path = "/discovery" + suffix
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": "application/json"}
    socket_path = os.environ.get("SUPERVISOR_SOCKET")
    token = os.environ.get("SUPERVISOR_TOKEN")
    if socket_path:
        connection = UnixConnection(socket_path)
        try:
            connection.request(method, path, body, headers)
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise HTTPError(path, response.status, "Supervisor rejected discovery", None, None)
                return _decode(response.read(_MAX_RESPONSE + 1))
        except HTTPError:
            raise
        except (OSError, http.client.HTTPException):
            # During migration, the socket can be advertised before it is mounted.
            # Fall back only for transport errors and only to the fixed internal API.
            if not token:
                raise
            _LOG.debug("Supervisor socket unavailable; using app-scoped TCP credential")
        finally:
            connection.close()
    if not token:
        raise OSError("Supervisor connection unavailable")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    headers["Authorization"] = "Bearer " + token
    with opener.open(Request("http://supervisor" + path, method=method, headers=headers, data=body), timeout=5) as response:
        return _decode(response.read(_MAX_RESPONSE + 1))


def publish_discovery(data_dir: Path, token: str | None) -> bool:
    host = socket.gethostname().lower().replace("_", "-")
    if not valid_host(host, "ingress"):
        _LOG.warning("MCP discovery: unexpected internal app hostname")
        return False
    return _publish(data_dir, "mcp", {"url": f"http://{host}:8099/mcp", "token": token} if token else None)


def publish_native_discovery(data_dir: Path, bridge_token: str, task_token: str, instance_id: str) -> bool:
    host = socket.gethostname().lower().replace("_", "-")
    if not valid_host(host, "ingress"):
        _LOG.warning("Native discovery: unexpected internal app hostname")
        return False
    return _publish(data_dir, "jarvis_autonomy", {"host": host, "bridge_token": bridge_token,
        "task_token": task_token, "instance_id": instance_id})


def _publish(data_dir: Path, service: str, config: dict | None) -> bool:
    if not supervisor_available():
        _LOG.warning("Discovery %s: Supervisor connection not provided", service)
        return False
    marker = data_dir / ("mcp-discovery.json" if service == "mcp" else "native-discovery.json")
    try:
        if config:
            # Supervisor updates an existing app/service message in place. Do not
            # delete it first: that creates a gap during app or HA startup.
            result = _request("POST", data={"service": service, "config": config})
            discovery_id = result["data"]["uuid"]
            if not isinstance(discovery_id, str):
                raise ValueError("Invalid discovery identity")
            UUID(discovery_id)
            marker.write_text(json.dumps({"uuid": discovery_id}))
            _LOG.info("Supervisor discovery published: %s", service)
        elif marker.exists():
            old = json.loads(marker.read_text())["uuid"]
            identity = UUID(old)
            # Older Jarvis versions normalized the UUID and could change its format.
            for candidate in dict.fromkeys((old, identity.hex, str(identity))):
                try:
                    _request("DELETE", "/" + candidate)
                    break
                except HTTPError as exc:
                    if exc.code != 404:
                        raise
            marker.unlink(missing_ok=True)
        return True
    except HTTPError as exc:
        _LOG.warning("Supervisor discovery %s rejected (HTTP %s)", service, exc.code)
    except (OSError, URLError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
        # Never include URLs, credentials, request/response content or exception text.
        _LOG.warning("Supervisor discovery %s failed (%s)", service, type(exc).__name__)
    return False
