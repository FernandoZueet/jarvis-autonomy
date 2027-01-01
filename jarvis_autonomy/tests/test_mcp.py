"""Exercise actual SDK JSON-RPC transport, policy, ownership and authorization."""
import pytest
from fastapi.testclient import TestClient
from jarvis_api.main import create_app
from jarvis_api.settings import Settings

TOKEN = "m" * 43
PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
RPC = {"Authorization": "Bearer " + TOKEN, "Accept": "application/json, text/event-stream",
       "MCP-Protocol-Version": "2025-11-25"}
URL = "http://local-jarvis-autonomy:8099"


def rpc(client, method, params=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    response = client.post("/mcp", headers=RPC, json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert "result" in result, result
    return result["result"]


def policy(client, key, enabled=True):
    result = client.patch("/api/v1/mcp/policy/" + key, headers=PANEL, json={"enabled": enabled})
    assert result.status_code == 200, result.text


def call(client, name, arguments):
    return rpc(client, "tools/call", {"name": name, "arguments": arguments})


def test_policy_and_mcp_ownership(tmp_path):
    settings = Settings(data_dir=tmp_path, mcp_token=TOKEN, mcp_allow_prompts=False)
    with TestClient(create_app(settings), base_url=URL, client=("172.30.32.2", 1234)) as client:
        result = rpc(client, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                            "clientInfo": {"name": "test", "version": "1"}})
        assert "tools" in result["capabilities"]
        assert {tool["name"] for tool in rpc(client, "tools/list")["tools"]} >= {"tasks_list", "prompts_create", "news_create_feed"}
        for module in ("prompts", "memory", "news"):
            policy(client, "module:" + module, False)
        policy(client, "module:tasks")
        module = next(m for m in client.get("/api/v1/mcp/policy", headers=PANEL).json()["modules"] if m["id"] == "tasks")
        assert module["enabled"] and all(t["enabled"] and t["exposed"] for t in module["tools"])
        tool_count = len(module["tools"])
        assert len(rpc(client, "tools/list")["tools"]) == tool_count
        args = {"name": "MCP test", "schedule_kind": "interval", "interval_seconds": 60}
        created = call(client, "tasks_create", args)["structuredContent"]
        assert created["enabled"]
        assert created["next_run"] is not None
        assert call(client, "tasks_create", {**args, "prompt": "Unauthorized prompt"}).get("isError")
        other = client.post("/api/v1/tasks", headers=PANEL, json={
            "name": "Human task", "schedule": {"kind": "interval", "seconds": 60}}).json()
        assert call(client, "tasks_get", {"task_id": other["id"]}).get("isError")
        assert [task["id"] for task in call(client, "tasks_list", {})["structuredContent"]["tasks"]] == [created["id"]]
        assert not call(client, "tasks_set_enabled", {"task_id": created["id"], "enabled": False})["structuredContent"]["enabled"]
        assert call(client, "tasks_set_enabled", {"task_id": created["id"], "enabled": True})["structuredContent"]["enabled"]
        policy(client, "tasks_create", False)
        assert call(client, "tasks_create", args).get("isError")
        assert "tasks_create" not in [tool["name"] for tool in rpc(client, "tools/list")["tools"]]
        policy(client, "module:tasks", False)
        assert rpc(client, "tools/list")["tools"] == []
        assert call(client, "tasks_delete", {"task_id": created["id"]}).get("isError")
        module = next(m for m in client.get("/api/v1/mcp/policy", headers=PANEL).json()["modules"] if m["id"] == "tasks")
        assert not module["enabled"] and not any(t["enabled"] for t in module["tools"])
    with TestClient(create_app(settings), base_url=URL, client=("172.30.32.2", 1234)) as client:
        assert rpc(client, "tools/list")["tools"] == []
        policy(client, "module:tasks")
        assert len(rpc(client, "tools/list")["tools"]) == tool_count
        module = next(m for m in client.get("/api/v1/mcp/policy", headers=PANEL).json()["modules"] if m["id"] == "tasks")
        assert all(t["enabled"] for t in module["tools"])


def test_endpoint_authorization(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, bridge_token="b"*43, task_token="t"*43, mcp_token=TOKEN))
    with TestClient(app, base_url=URL, client=("172.30.32.1", 1234)) as client:
        for token in ("b"*43, "t"*43, ""):
            assert client.post("/mcp", headers={"Authorization": "Bearer " + token}).status_code == 401
        assert client.post("/mcp", headers={**RPC, "Origin": "https://attacker.example"}).status_code == 403
        assert client.post("/mcp", headers={**RPC, "Host": "attacker.example"}).status_code == 403
        assert client.get("/api/v1/mcp/policy", headers=RPC).status_code == 403
        assert client.get("/api/v1/bridge/status", headers=RPC).status_code == 401
    with TestClient(create_app(Settings(data_dir=tmp_path)), base_url=URL) as client:
        assert client.post("/mcp", headers=RPC).status_code == 404
    with pytest.raises(ValueError):
        Settings(task_token=TOKEN, mcp_token=TOKEN)


def test_prompt_permission_revoked_for_scheduled_tasks(tmp_path):
    import time

    initial = Settings(data_dir=tmp_path, mcp_token=TOKEN, task_token="t"*43,
                       mcp_allow_prompts=True)
    with TestClient(create_app(initial), base_url=URL, client=("172.30.32.2", 1234)) as client:
        for key in ("module:tasks", "tasks_create", "tasks_set_enabled"):
            policy(client, key)
        args = {"name": "Approved", "schedule_kind": "interval", "interval_seconds": 60,
                "prompt": "Summarize the weather"}
        created = call(client, "tasks_create", args)["structuredContent"]
        enabled = created
        assert enabled["enabled"]
    # Revocation survives restart; ownership is retained even without MCP token.
    app = create_app(Settings(data_dir=tmp_path, task_token="t"*43))
    with TestClient(app, base_url=URL, client=("172.30.32.2", 1234)) as client:
        scheduler = app.state.task_service.scheduler
        scheduler.clock = lambda: enabled["next_run"]
        client.portal.call(scheduler.wake)
        for _ in range(50):
            history = client.get(f"/api/v1/tasks/{created['id']}/runs", headers=PANEL).json()
            if history and history[0]["status"] == "failed":
                break
            time.sleep(0.02)
        assert history[0]["status"] == "failed"
        assert app.state.dispatch.pending is None


def test_supervisor_discovery_payload_and_removal(tmp_path, monkeypatch):
    import json
    from uuid import uuid4
    from jarvis_api.mcp_tools import discovery

    discovery_id = str(uuid4())
    requests = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *_args): pass
        def read(self, _limit):
            return json.dumps({"data": {"uuid": discovery_id}}).encode()

    class Opener:
        def open(self, request, timeout):
            requests.append(request)
            return Response()

    monkeypatch.setenv("SUPERVISOR_TOKEN", "supervisor-test-token")
    monkeypatch.delenv("SUPERVISOR_SOCKET", raising=False)
    monkeypatch.setattr(discovery.socket, "gethostname", lambda: "local-jarvis-autonomy")
    monkeypatch.setattr(discovery, "build_opener", lambda *_args: Opener())
    discovery.publish_discovery(tmp_path, TOKEN)
    assert requests[0].full_url == "http://supervisor/discovery"
    assert json.loads(requests[0].data) == {"service": "mcp", "config": {
        "url": URL + "/mcp", "token": TOKEN}}
    marker = tmp_path / "mcp-discovery.json"
    assert json.loads(marker.read_text()) == {"uuid": discovery_id}
    assert TOKEN not in marker.read_text()
    discovery.publish_discovery(tmp_path, None)
    assert requests[1].get_method() == "DELETE"
    assert requests[1].full_url.endswith(discovery_id)
    assert not marker.exists()


def test_saved_prompt_exposure_and_task_permissions(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, mcp_token=TOKEN, mcp_allow_prompts=True))
    with TestClient(app, base_url=URL, client=("172.30.32.2", 1234)) as client:
        for slug, allowed in (("private", False), ("shared", True)):
            response = client.post("/api/v1/prompts", headers=PANEL, json={"name": slug, "slug": slug,
                "template": "{{ 1+1 }}", "mcp_enabled": allowed})
            assert response.status_code == 201, response.text
        for key in ("module:prompts", "prompts_list", "prompts_render", "module:tasks", "tasks_create"):
            policy(client, key)
        shared = call(client, "prompts_list", {})["structuredContent"]["prompts"]
        assert [item["slug"] for item in shared] == ["shared"]
        assert "template" not in shared[0]
        assert call(client, "prompts_render", {"slug": "private"}).get("isError")
        args = {"name": "Schedule prompt", "schedule_kind": "interval", "interval_seconds": 60}
        assert call(client, "tasks_create", {**args, "prompt_slug": "private"}).get("isError")
        assert call(client, "tasks_create", {**args, "prompt_slug": "shared"}).get("isError")
        assert call(client, "tasks_create", {**args, "prompt": "Summarize the weather"})["structuredContent"]["enabled"]

        policy(client, "module:prompts", False)
        assert call(client, "prompts_list", {}).get("isError")


def test_mcp_rejects_retired_state_and_voice_tasks(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, mcp_token=TOKEN, mcp_allow_prompts=True))
    with TestClient(app, base_url=URL, client=("172.30.32.2", 1234)) as client:
        policy(client, "module:tasks")
        names = [tool["name"] for tool in rpc(client, "tools/list")["tools"]]
        assert "events_list_entities" not in names
        assert call(client, "tasks_create", {"name": "Door", "schedule_kind": "state", "event_entity_id": "sensor.door"}).get("isError")
        assert call(client, "tasks_create", {"name": "Voice", "schedule_kind": "interval", "interval_seconds": 60,
                    "prompt": "Hello", "target": "assist_satellite.office", "message": "Hello"}).get("isError")


def test_panel_distinguishes_enabled_tools_from_actual_exposure(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app, base_url=URL, client=("172.30.32.2", 1234)) as client:
        response = client.get("/api/v1/mcp/policy", headers=PANEL)
        assert response.status_code == 200
        data = response.json()
        assert data["configured"] is False
        memory = next(module for module in data["modules"] if module["id"] == "memory")
        assert memory["enabled"] and all(tool["enabled"] for tool in memory["tools"])
        assert not any(tool["exposed"] for tool in memory["tools"])

    configured = create_app(Settings(data_dir=tmp_path, mcp_token=TOKEN))
    with TestClient(configured, base_url=URL, client=("172.30.32.2", 1234)) as client:
        data = client.get("/api/v1/mcp/policy", headers=PANEL).json()
        memory = next(module for module in data["modules"] if module["id"] == "memory")
        assert data["configured"] and all(tool["exposed"] for tool in memory["tools"])
        policy(client, "memory_get", False)
        memory = next(module for module in client.get("/api/v1/mcp/policy", headers=PANEL).json()["modules"] if module["id"] == "memory")
        assert sum(tool["enabled"] for tool in memory["tools"]) == len(memory["tools"]) - 1
        assert sum(tool["exposed"] for tool in memory["tools"]) == len(memory["tools"]) - 1


def test_news_mcp_pagination_is_limited_to_five():
    from pydantic import ValidationError
    from jarvis_api.mcp_tools.registry import NewsPage, NewsSearch, Page
    for schema in (NewsPage, NewsSearch):
        assert schema().limit == 5
        assert schema(limit=5, offset=5).offset == 5
        with pytest.raises(ValidationError):
            schema(limit=6)
    assert Page().limit == 20  # Other MCP modules retain their defaults.


def test_mcp_feed_list_respects_five_result_pages(tmp_path):
    settings = Settings(data_dir=tmp_path, mcp_token=TOKEN)
    with TestClient(create_app(settings), base_url=URL, client=("172.30.32.2", 1234)) as client:
        for index in range(6):
            response = client.post("/api/v1/news/feeds", headers=PANEL, json={
                "name": f"Feed {index}", "url": f"https://example.com/feed-{index}.xml",
                "enabled": False, "mcp_enabled": True})
            assert response.status_code == 201, response.text
        first = call(client, "news_list_feeds", {})["structuredContent"]["feeds"]
        second = call(client, "news_list_feeds", {"offset": 5})["structuredContent"]["feeds"]
        assert len(first) == 5 and len(second) == 1
        assert not {feed["id"] for feed in first} & {feed["id"] for feed in second}
        assert call(client, "news_list_feeds", {"limit": 6}).get("isError")


def test_mcp_can_create_a_shared_prompt_when_create_tool_enabled(tmp_path):
    settings = Settings(data_dir=tmp_path, mcp_token=TOKEN, mcp_allow_prompts=True)
    with TestClient(create_app(settings), base_url=URL, client=("172.30.32.2", 1234)) as client:
        result = call(client, "prompts_create", {"name": "Example", "slug": "example",
                     "template": "{{ 1 + 1 }}", "mcp_enabled": True})
        assert result["structuredContent"]["mcp_enabled"] is True
        listed = call(client, "prompts_list", {})["structuredContent"]["prompts"]
        assert [item["slug"] for item in listed] == ["example"]
        policy(client, "prompts_create", False)
        assert call(client, "prompts_create", {"name": "Other", "slug": "other",
                    "template": "Hello", "mcp_enabled": True}).get("isError")
