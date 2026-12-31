"""Memory persistence, indexed search, expiration and MCP isolation."""
import time
import pytest
from fastapi.testclient import TestClient
from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from jarvis_api.memory import store as memory_module

TOKEN = "m" * 43
TASK_TOKEN = "t" * 43
URL = "http://local-jarvis-autonomy:8099"
PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
RPC = {"Authorization": "Bearer " + TOKEN, "Accept": "application/json, text/event-stream",
       "MCP-Protocol-Version": "2025-11-25"}
BASE = "/api/v1/memory"
DATA = {"title": "Coffee routine", "content": "Prefers espresso before breakfast",
        "category": "Preferences", "tags": ["Morning", "Coffee", "COFFEE"]}


def client_for(tmp_path, **options):
    return TestClient(create_app(Settings(data_dir=tmp_path, **options)), base_url=URL,
                      client=("172.30.32.2", 1234))


def create(client, **fields):
    response = client.post(BASE, headers=PANEL, json={**DATA, **fields})
    assert response.status_code == 201, response.text
    return response.json()


def rpc(client, method, **params):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, headers=RPC)
    assert response.status_code == 200, response.text
    return response.json()["result"]


def tool(client, name, **arguments):
    return rpc(client, "tools/call", name=name, arguments=arguments)


def policy(client, key, enabled=True):
    response = client.patch("/api/v1/mcp/policy/" + key, headers=PANEL, json={"enabled": enabled})
    assert response.status_code == 200, response.text


def test_crud_search_revision_restart(tmp_path):
    with client_for(tmp_path) as client:
        assert client.post(BASE, json=DATA).status_code == 401
        assert client.post(BASE, headers=PANEL, json={**DATA, "content": " "}).status_code == 422
        assert client.post(BASE, headers=PANEL, json={**DATA, "content": "🙂" * 2000}).status_code == 422
        record = create(client)
        assert record["mcp_enabled"] is False
        assert record["category"] == "preferences" and record["tags"] == ["coffee", "morning"]
        path = BASE + "/" + record["id"]
        other = create(client, title="Another preference", content="Likes tea after dinner", category="Evening", tags=["drink"])
        results = client.get(BASE, headers=PANEL, params={"query": "espresso breakfast", "category": "PREFERENCES", "tag": "morning"}).json()
        assert [item["id"] for item in results] == [record["id"]]
        # FTS syntax is treated as quoted literal terms and never executed.
        assert client.get(BASE, headers=PANEL, params={"query": '" OR *'}).status_code == 200
        edit = {**DATA, "content": "Prefers cappuccino instead", "revision": 1, "mcp_enabled": True}
        changed = client.put(path, headers=PANEL, json=edit)
        assert changed.status_code == 200, changed.text
        assert changed.json()["revision"] == 2
        assert client.put(path, headers=PANEL, json=edit).status_code == 409
        assert client.get(BASE, headers=PANEL, params={"query": "espresso"}).json() == []
        assert client.get(BASE, headers=PANEL, params={"query": "cappuccino"}).json()[0]["id"] == record["id"]
        assert client.delete(BASE + "/" + other["id"], headers=PANEL).status_code == 204
        assert client.get(BASE, headers=PANEL, params={"query": "tea"}).json() == []
    with client_for(tmp_path) as client:
        assert client.get(path, headers=PANEL).json()["content"] == "Prefers cappuccino instead"
        assert client.delete(path, headers=PANEL).status_code == 204
        assert client.get(path, headers=PANEL).status_code == 404


def test_expiration_and_storage_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_module, "MAX_MEMORIES", 2)
    now = int(time.time())
    with client_for(tmp_path) as client:
        assert client.post(BASE, headers=PANEL, json={**DATA, "expires_at": now - 1}).status_code == 409
        record = create(client, expires_at=now + 3600)
        create(client)
        assert client.post(BASE, headers=PANEL, json=DATA).status_code == 409
        monkeypatch.setattr(memory_module.time, "time", lambda: now + 7200)
        assert client.get(BASE + "/" + record["id"], headers=PANEL).status_code == 404
        assert len(client.get(BASE, headers=PANEL).json()) == 1
        create(client, title="Replacement")


def test_mcp_private_shared_ownership_and_revocation(tmp_path):
    with client_for(tmp_path, mcp_token=TOKEN) as client:
        private = create(client, title="Private fact")
        shared = create(client, title="Shared fact", mcp_enabled=True)
        names = ("memory_search", "memory_get", "memory_create", "memory_update", "memory_delete")
        policy(client, "module:memory", False)
        for name in names:
            policy(client, name)
        assert tool(client, "memory_search").get("isError")
        for module in ("tasks", "prompts", "news"):
            policy(client, "module:" + module, False)
        policy(client, "module:memory")
        assert {item["name"] for item in rpc(client, "tools/list")["tools"]} == set(names)
        assert [item["id"] for item in tool(client, "memory_search")["structuredContent"]["memories"]] == [shared["id"]]
        assert tool(client, "memory_get", memory_id=private["id"]).get("isError")
        assert tool(client, "memory_delete", memory_id=shared["id"]).get("isError")
        owned = tool(client, "memory_create", title="AI preference", content="Observed user prefers coffee")["structuredContent"]
        assert owned["origin"] == "mcp" and owned["mcp_enabled"]
        assert "owner_id" not in owned
        assert tool(client, "memory_update", memory_id=shared["id"], title="Change", content="Do not allow", revision=1).get("isError")
        edited = tool(client, "memory_update", memory_id=owned["id"], title="Edit", content="Updated", revision=1)
        assert edited["structuredContent"]["revision"] == 2
        assert client.put(BASE + "/" + owned["id"], headers=PANEL,
                          json={**DATA, "revision": 2, "mcp_enabled": False}).status_code == 200
        assert tool(client, "memory_get", memory_id=owned["id"]).get("isError")
        assert tool(client, "memory_delete", memory_id=owned["id"]).get("isError")
        policy(client, "memory_search", False)
        assert tool(client, "memory_search").get("isError")
        policy(client, "module:memory", False)
        assert rpc(client, "tools/list")["tools"] == []


def test_native_access(tmp_path):
    with client_for(tmp_path, task_token=TASK_TOKEN) as client:
        native = "/api/v1/bridge/memory"
        assert client.get(native).status_code == 401
        status = client.app.state.instance_id
        headers = {"Authorization": "Bearer " + TASK_TOKEN, "X-Jarvis-Instance": status}
        assert client.post(native, headers=headers, json=DATA).status_code == 201
        assert client.get(native, headers=headers).json()[0]["content"] == DATA["content"]


def test_memory_archive_roundtrip_and_duplicates(tmp_path):
    with client_for(tmp_path) as client:
        original = create(client, mcp_enabled=True)
        archive = client.get(BASE + "/export", headers=PANEL)
        assert archive.status_code == 200
        payload = archive.json()
        assert payload["version"] == 1 and len(payload["memories"]) == 1
        duplicate = client.post(BASE + "/import", headers=PANEL, json=payload)
        assert duplicate.json() == {"imported": 0, "skipped": 1}
        assert client.delete(BASE + "/" + original["id"], headers=PANEL).status_code == 204
        restored = client.post(BASE + "/import", headers=PANEL, json=payload)
        assert restored.json() == {"imported": 1, "skipped": 0}
        item = client.get(BASE, headers=PANEL).json()[0]
        assert item["content"] == original["content"]
        assert item["mcp_enabled"] is False and item["origin"] == "human"
        assert client.post(BASE + "/import", headers=PANEL, json={"version": 2, "memories": []}).status_code == 422


def test_memory_sorting_applies_before_pagination(tmp_path):
    with client_for(tmp_path) as client:
        for title in ("Zulu", "Alpha", "Mike"):
            create(client, title=title)
        params = {"sort_by": "title", "direction": "asc", "limit": 1}
        assert client.get(BASE, headers=PANEL, params=params).json()[0]["title"] == "Alpha"
        assert client.get(BASE, headers=PANEL, params={**params, "offset": 1}).json()[0]["title"] == "Mike"
        assert client.get(BASE, headers=PANEL, params={**params, "direction": "desc"}).json()[0]["title"] == "Zulu"
        assert client.get(BASE, headers=PANEL, params={"sort_by": "invalid"}).status_code == 422
