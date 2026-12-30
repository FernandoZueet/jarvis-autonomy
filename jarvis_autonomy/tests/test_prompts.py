"""Named prompt CRUD, revision safety, render handoff and scheduling."""
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from jarvis_api.main import create_app
from jarvis_api.settings import Settings

PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
TOKEN = "t" * 43
BASE = "/api/v1/prompts"
BODY = {"slug": "weather", "name": "Weather", "description": "Morning weather",
        "template": "Weather: {{ states('sensor.weather') }}"}
TASK = {"name": "Morning", "schedule": {"kind": "interval", "seconds": 60},
        "prompt_slug": "weather", "variables": {"name": "Fernando"}}


def test_crud_revisions_reference_and_restart(tmp_path):
    settings = Settings(data_dir=tmp_path)
    with TestClient(create_app(settings), client=("172.30.32.2", 1234)) as client:
        assert client.post(BASE, json=BODY).status_code == 401
        assert client.post(BASE + "/preview", headers=PANEL, json={"template": "{{ 1 + 1 }}"}).status_code == 409
        assert client.post(BASE, headers=PANEL, json={**BODY, "slug": "../bad"}).status_code == 422
        assert client.post(BASE, headers=PANEL, json=BODY).status_code == 201
        assert client.post(BASE, headers=PANEL, json=BODY).status_code == 409
        data = client.get(BASE, headers=PANEL).json()[0]
        assert data["slug"] == "weather" and data["mcp_enabled"] is False
        assert "template" not in data
        path = BASE + "/weather"
        assert client.get(path, headers=PANEL).json()["template"] == BODY["template"]
        update = {"name": "Weather 2", "template": "{{ variables.name }}", "revision": 1}
        assert client.put(path, headers=PANEL, json=update).json()["revision"] == 2
        assert client.put(path, headers=PANEL, json=update).status_code == 409
        rev = client.get(path + "/revisions", headers=PANEL).json()
        assert [item["revision"] for item in rev] == [2, 1]
        assert rev[1]["template"] == BODY["template"]
        assert client.post("/api/v1/tasks", headers=PANEL, json={**TASK, "prompt": "Both"}).status_code == 409
        assert client.post("/api/v1/tasks", headers=PANEL, json={**TASK, "prompt_slug": "missing"}).status_code == 409
        task = client.post("/api/v1/tasks", headers=PANEL, json=TASK)
        assert task.status_code == 201, task.text
        assert task.json()["definition"]["handler"] == "ha.prompt"
        assert client.delete(path, headers=PANEL).status_code == 409
        task_id = task.json()["id"]
    with TestClient(create_app(settings), client=("172.30.32.2", 1234)) as client:
        assert client.get(path, headers=PANEL).json()["revision"] == 2
        assert client.delete("/api/v1/tasks/" + task_id, headers=PANEL).status_code == 204
        assert client.delete(path, headers=PANEL).status_code == 204
        assert client.get(path, headers=PANEL).status_code == 404


def take(client, url, headers):
    for _ in range(100):
        response = client.post(url, headers=headers)
        if response.status_code == 200:
            return response.json()
        assert response.status_code == 204, response.text
        time.sleep(0.02)
    raise AssertionError("No handoff")


def test_preview_and_latest_revision_at_execution(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client, ThreadPoolExecutor(max_workers=1) as pool:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        assert client.put("/api/v1/bridge/dispatch/targets", headers=bridge, json={"templates_enabled": True}).status_code == 204
        assert client.post(BASE, headers=PANEL, json=BODY).status_code == 201
        task = client.post("/api/v1/tasks", headers=PANEL, json=TASK).json()
        new_template = "Hello {{ variables.name }}"
        assert client.put(BASE + "/weather", headers=PANEL, json={"name": "Weather", "template": new_template, "revision": 1}).status_code == 200
        future = pool.submit(client.post, BASE + "/weather/render", headers=PANEL, json={"variables": {"name": "Preview"}})
        preview = take(client, "/api/v1/bridge/render/next", bridge)
        assert preview["template"] == new_template and preview["variables"] == {"name": "Preview"}
        assert client.post("/api/v1/bridge/render/next", headers=bridge).status_code == 204
        result_url = "/api/v1/bridge/render/" + preview["run_id"] + "/result"
        assert client.post(result_url, headers=bridge, json={"ok": True, "output": "Hello Preview"}).status_code == 204
        assert future.result(timeout=3).json() == {"output": "Hello Preview"}
        assert client.post(result_url, headers=bridge, json={"ok": True}).status_code == 409
        path = "/api/v1/tasks/" + task["id"]
        assert client.patch(path + "/enabled", headers=PANEL, json={"enabled": True}).status_code == 200
        time.sleep(.1)
        future = pool.submit(client.post, path + "/runs", headers=PANEL)
        job = take(client, "/api/v1/bridge/dispatch/next", bridge)
        assert job["prompt"] is None and job["template"] == new_template
        assert job["variables"] == TASK["variables"]
        assert client.post("/api/v1/bridge/dispatch/" + job["run_id"] + "/result",
                           headers=bridge, json={"ok": True, "output": "Good morning"}).status_code == 204
        assert future.result(timeout=3).json()["output"] == "Good morning"


def test_revision_retention(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path)), client=("172.30.32.2", 1234)) as client:
        assert client.post(BASE, headers=PANEL, json=BODY).status_code == 201
        for rev in range(1, 22):
            assert client.put(BASE + "/weather", headers=PANEL, json={"name": "Weather", "template": str(rev), "revision": rev}).status_code == 200
        revisions = client.get(BASE + "/weather/revisions", headers=PANEL).json()
        assert len(revisions) == 20
        assert revisions[0]["revision"] == 22 and revisions[-1]["revision"] == 3
