"""Saved prompt default data, caller overrides, revision history and MCP checks."""
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from jarvis_api.main import create_app
from jarvis_api.settings import Settings

PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
TOKEN = "t" * 43
MCP = "m" * 43
BASE = "/api/v1/prompts"
BODY = {"slug": "greeting", "name": "Greeting", "template": "Hello {{ variables.name }}",
        "default_variables": {"name": "Default", "city": "Andradas"}, "mcp_enabled": True}


def take(client, url, headers):
    for _ in range(100):
        result = client.post(url, headers=headers)
        if result.status_code == 200:
            return result.json()
        assert result.status_code == 204, result.text
        time.sleep(0.02)
    raise AssertionError("No render handoff")


def test_prompt_defaults_revision_and_merge(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client, ThreadPoolExecutor(max_workers=1) as pool:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        response = client.post(BASE, headers=PANEL, json=BODY)
        assert response.status_code == 201, response.text
        assert response.json()["default_variables"] == BODY["default_variables"]
        assert client.post(BASE, headers=PANEL, json={**BODY, "slug": "invalid", "default_variables": {"long": "x" * 4100}}).status_code == 422
        assert client.put("/api/v1/bridge/dispatch/targets", headers=bridge, json={"templates_enabled": True}).status_code == 204
        path = BASE + "/greeting"
        assert client.get(path, headers=PANEL).json()["default_variables"] == BODY["default_variables"]
        update = {key: value for key, value in BODY.items() if key != "slug"}
        update["default_variables"] = {"name": "Latest", "city": "Andradas", "raw": "{{ 1 + 1 }}"}
        update["revision"] = 1
        result = client.put(path, headers=PANEL, json=update)
        assert result.status_code == 200, result.text
        revisions = client.get(path + "/revisions", headers=PANEL).json()
        assert revisions[1]["default_variables"] == BODY["default_variables"]
        future = pool.submit(client.post, path + "/render", headers=PANEL, json={"variables": {"name": "Caller"}})
        job = take(client, "/api/v1/bridge/render/next", bridge)
        assert job["variables"] == {"name": "Caller", "city": "Andradas", "raw": "{{ 1 + 1 }}"}
        assert client.post("/api/v1/bridge/render/" + job["run_id"] + "/result", headers=bridge,
                           json={"ok": True, "output": "Hello Caller"}).status_code == 204
        assert future.result(timeout=3).json()["output"] == "Hello Caller"
        # Each map is valid alone, but merged output may exceed the bound.
        assert client.post(path + "/render", headers=PANEL, json={"variables": {"large": "x" * 4080}}).status_code in (409, 422)

        task = client.post("/api/v1/tasks", headers=PANEL, json={"name": "Greeting",
             "schedule": {"kind": "interval", "seconds": 60}, "prompt_slug": "greeting",
             "variables": {"name": "Scheduled"}}).json()
        task_url = "/api/v1/tasks/" + task["id"]
        assert client.patch(task_url + "/enabled", headers=PANEL, json={"enabled": True}).status_code == 200
        time.sleep(.1)
        future = pool.submit(client.post, task_url + "/runs", headers=PANEL)
        job = take(client, "/api/v1/bridge/dispatch/next", bridge)
        assert job["variables"] == {"name": "Scheduled", "city": "Andradas", "raw": "{{ 1 + 1 }}"}
        assert client.post("/api/v1/bridge/dispatch/" + job["run_id"] + "/result", headers=bridge,
                           json={"ok": True, "output": "Hello Scheduled"}).status_code == 204
        assert future.result(timeout=3).json()["output"] == "Hello Scheduled"


def test_prompt_defaults_mcp_render_and_revocation(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN, mcp_token=MCP, mcp_allow_prompts=True))
    rpc = {"Authorization": "Bearer " + MCP, "Accept": "application/json, text/event-stream",
           "MCP-Protocol-Version": "2025-11-25"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "prompts_render", "arguments": {"slug": "greeting", "variables_json": '{"name":"MCP"}'}}}
    with TestClient(app, base_url="http://local-jarvis-autonomy:8099", client=("172.30.32.2", 1234)) as client, ThreadPoolExecutor(max_workers=1) as pool:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        assert client.put("/api/v1/bridge/dispatch/targets", headers=bridge, json={"templates_enabled": True}).status_code == 204
        assert client.post(BASE, headers=PANEL, json=BODY).status_code == 201
        for key in ("module:prompts", "prompts_render", "prompts_list"):
            assert client.patch("/api/v1/mcp/policy/" + key, headers=PANEL, json={"enabled": True}).status_code == 200
        future = pool.submit(client.post, "/mcp", headers=rpc, json=body)
        job = take(client, "/api/v1/bridge/render/next", bridge)
        assert job["variables"] == {"name": "MCP", "city": "Andradas"}
        assert client.post("/api/v1/bridge/render/" + job["run_id"] + "/result", headers=bridge,
                           json={"ok": True, "output": "Hello MCP"}).status_code == 204
        assert future.result(timeout=3).json()["result"]["structuredContent"]["output"] == "Hello MCP"
        update = {key: value for key, value in BODY.items() if key != "slug"}
        assert client.put(BASE + "/greeting", headers=PANEL, json={**update, "revision": 1, "mcp_enabled": False}).status_code == 200
        assert client.post("/mcp", headers=rpc, json=body).json()["result"]["isError"]
