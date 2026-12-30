"""Cover the real Unix HTTP transport and compatibility with TCP discovery."""
from http.server import BaseHTTPRequestHandler
from socketserver import UnixStreamServer
from threading import Thread
from uuid import uuid4
import json
import pytest

from jarvis_api.settings import Settings
from jarvis_api.credentials import provision_credentials
from jarvis_api.mcp_tools import discovery


def test_native_discovery_socket_without_token(tmp_path, monkeypatch):
    # Keep the Unix socket path short enough for the kernel socket address.
    import tempfile
    from pathlib import Path
    requests = []
    discovery_id = uuid4().hex

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), body))
            payload = json.dumps({"result": "ok", "data": {"uuid": discovery_id}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    with tempfile.TemporaryDirectory(prefix="jarvis-sock-") as directory:
        socket_path = str(Path(directory) / "supervisor.sock")
        try:
            server = UnixStreamServer(socket_path, Handler)
        except PermissionError:
            pytest.skip("This execution environment disallows AF_UNIX sockets")
        with server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
                monkeypatch.setenv("SUPERVISOR_SOCKET", socket_path)
                monkeypatch.setenv("JARVIS_MODE", "ingress")
                monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
                monkeypatch.setattr(discovery.socket, "gethostname", lambda: "local-jarvis-autonomy")
                config = provision_credentials(Settings.from_env())
                assert config.automatic_credentials and config.bridge_token
                identity = str(uuid4())
                for _ in range(2):
                    assert discovery.publish_native_discovery(tmp_path, config.bridge_token, config.task_token, identity)
                assert len(requests) == 2
                path, auth, body = requests[0]
                assert path == "/discovery" and auth is None
                assert body == {"service": "jarvis_autonomy", "config": {"host": "local-jarvis-autonomy",
                    "bridge_token": config.bridge_token, "task_token": config.task_token, "instance_id": identity}}
                assert requests[1] == requests[0]
                assert json.loads((tmp_path / "native-discovery.json").read_text()) == {"uuid": discovery_id}
            finally:
                server.shutdown()
                thread.join(2)


def test_no_supervisor_connection_reports_failure(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("SUPERVISOR_SOCKET", raising=False)
    monkeypatch.setattr(discovery.socket, "gethostname", lambda: "local-jarvis-autonomy")
    assert not discovery.publish_native_discovery(tmp_path, "b"*43, "t"*43, str(uuid4()))
    assert "Supervisor connection not provided" in caplog.text


def test_socket_only_publication_mocked(tmp_path, monkeypatch):
    calls = []
    discovery_id = uuid4().hex

    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *_args): pass
        def read(self, _limit):
            return json.dumps({"data": {"uuid": discovery_id}}).encode()

    class Connection:
        def __init__(self, path):
            assert path == "/run/api/supervisor.sock"
        def request(self, method, path, body, headers):
            calls.append((method, path, json.loads(body), headers))
        def getresponse(self): return Response()
        def close(self): pass

    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("SUPERVISOR_SOCKET", "/run/api/supervisor.sock")
    monkeypatch.setenv("JARVIS_MODE", "ingress")
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(discovery, "UnixConnection", Connection)
    monkeypatch.setattr(discovery.socket, "gethostname", lambda: "local-jarvis-autonomy")
    config = provision_credentials(Settings.from_env())
    identity = str(uuid4())
    assert config.automatic_credentials
    assert discovery.publish_native_discovery(tmp_path, config.bridge_token, config.task_token, identity)
    method, path, body, headers = calls[0]
    assert (method, path) == ("POST", "/discovery")
    assert "Authorization" not in headers
    assert body["config"]["instance_id"] == identity
    assert body["config"]["bridge_token"] == config.bridge_token
    assert json.loads((tmp_path / "native-discovery.json").read_text()) == {"uuid": discovery_id}
