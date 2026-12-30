"""Publish the local MCP capability using only Supervisor discovery permission."""
import json
import logging
import os
from pathlib import Path
import socket
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from uuid import UUID

from .transport import valid_host

_LOG = logging.getLogger(__name__)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def publish_discovery(data_dir: Path, token: str | None) -> None:
    supervisor = os.environ.get("SUPERVISOR_TOKEN")
    if not supervisor:
        return
    marker = data_dir / "mcp-discovery.json"
    opener = build_opener(ProxyHandler({}), NoRedirect())
    headers = {"Authorization": "Bearer " + supervisor, "Content-Type": "application/json"}

    def request(method, suffix, data=None):
        with opener.open(Request("http://supervisor/discovery" + suffix, method=method, headers=headers,
                                 data=json.dumps(data).encode() if data is not None else None), timeout=5) as response:
            raw = response.read(16_385)
            if len(raw) > 16_384:
                raise ValueError("Discovery response too large")
            return json.loads(raw) if raw else {}

    try:
        if marker.exists():
            old = str(UUID(json.loads(marker.read_text())["uuid"]))
            try:
                request("DELETE", "/" + old)
            except HTTPError as exc:
                if exc.code != 404:
                    raise
            marker.unlink(missing_ok=True)
        if token:
            host = socket.gethostname().lower().replace("_", "-")
            if not valid_host(host, "ingress"):
                _LOG.warning("Unable to discover MCP: unsupported app hostname")
                return
            result = request("POST", "", {"service": "mcp", "config": {
                "url": f"http://{host}:8099/mcp", "token": token}})
            discovery_id = str(UUID(result["data"]["uuid"]))
            marker.write_text(json.dumps({"uuid": discovery_id}))
    except Exception:
        # Never log request headers, credentials or response bodies.
        _LOG.warning("MCP discovery could not be refreshed")
