"""Panel-only editor AI: bounded, authenticated, transient HA handoff."""
from concurrent.futures import ThreadPoolExecutor
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from jarvis_api.prompts import improve as improve_module

BASE = "/api/v1/prompts/improve"
NEXT = "/api/v1/bridge/improve/next"
PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
TOKEN = "t" * 43
TARGET = "ai_task.editor"


def take(client, bridge):
    for _ in range(100):
        response = client.post(NEXT, headers=bridge)
        if response.status_code == 200:
            return response.json()
        assert response.status_code == 204, response.text
        time.sleep(.02)
    raise AssertionError("No editor job")


def provision(client, bridge):
    assert client.put("/api/v1/bridge/settings", headers=bridge,
                      json={"ai_task_entity": TARGET}).status_code == 200
    assert client.put("/api/v1/bridge/dispatch/targets", headers=bridge,
                      json={"default_ai_task": TARGET, "targets": [TARGET]}).status_code == 204
    assert client.post(NEXT, headers=bridge).status_code == 204


def test_auth_settings_and_validation(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        assert client.post(BASE, json={"text": "draft", "mode": "task"}).status_code == 401
        assert client.post(NEXT, headers=PANEL).status_code == 401
        assert client.post(NEXT, headers={**bridge, "X-Jarvis-Instance": "bad"}).status_code == 403
        assert client.post(BASE, headers=PANEL, json={"text": "", "mode": "task"}).status_code == 422
        assert client.post(BASE, headers=PANEL, json={"text": "x" * 3001, "mode": "task"}).status_code == 422
        assert client.post(BASE, headers=PANEL, json={"text": "draft", "mode": "task"}).status_code == 409
        assert client.post("/api/v1/bridge/prompts/improve", headers=bridge,
                           json={"text": "Draft", "mode": "task"}).status_code in (404, 405)
        assert client.put("/api/v1/bridge/settings", headers=bridge,
                          json={"ai_task_entity": TARGET}).status_code == 200
        assert client.post(BASE, headers=PANEL, json={"text": "draft", "mode": "task"}).status_code == 409
        assert client.put("/api/v1/bridge/dispatch/targets", headers=bridge,
                          json={"default_ai_task": TARGET, "targets": [TARGET]}).status_code == 204
        assert client.post(BASE, headers=PANEL, json={"text": "draft", "mode": "task"}).status_code == 409
        inventory = client.get("/api/v1/tasks/targets", headers=PANEL).json()
        assert TARGET not in inventory["targets"]


def test_success_single_delivery_and_cooldown(tmp_path, monkeypatch):
    monkeypatch.setattr(improve_module, "COOLDOWN", 60)
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN, daily_ai_limit=0))
    with TestClient(app, client=("172.30.32.2", 1234)) as client, ThreadPoolExecutor(max_workers=1) as pool:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        provision(client, bridge)
        future = pool.submit(client.post, BASE, headers=PANEL, json={
            "text": "", "instructions": "write a greeting", "mode": "prompt"})
        job = take(client, bridge)
        assert job["text"] == "" and job["instructions"] == "write a greeting" and job["mode"] == "prompt"
        assert job["target"] == TARGET and job["expires_at"] > time.time()
        assert client.post(NEXT, headers=bridge).status_code == 204
        assert client.post(BASE, headers=PANEL, json={"text": "other", "mode": "task"}).status_code == 409
        result = "/api/v1/bridge/improve/" + job["run_id"] + "/result"
        assert client.post("/api/v1/bridge/improve/" + str(uuid4()) + "/result",
                           headers=bridge, json={"ok": True, "output": "wrong"}).status_code == 409
        assert client.post(result, headers=bridge, json={"ok": True, "output": "Hello {{ 2 + 2 }}"}).status_code == 204
        assert future.result(timeout=3).json() == {"output": "Hello {{ 2 + 2 }}"}
        assert client.post(result, headers=bridge, json={"ok": True, "output": "Replay"}).status_code == 409
        assert client.post(BASE, headers=PANEL, json={"text": "Other", "mode": "task"}).status_code == 409
        assert client.get("/api/v1/prompts", headers=PANEL).json() == []
        assert client.get("/api/v1/tasks", headers=PANEL).json() == []


def test_output_limits_and_safe_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(improve_module, "COOLDOWN", 0)
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client, ThreadPoolExecutor(max_workers=1) as pool:
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        provision(client, bridge)

        def improve(mode, result, text="draft", instructions=""):
            future = pool.submit(client.post, BASE, headers=PANEL,
                                 json={"text": text, "mode": mode, "instructions": instructions})
            job = take(client, bridge)
            assert client.post("/api/v1/bridge/improve/" + job["run_id"] + "/result",
                               headers=bridge, json=result).status_code == 204
            return future.result(timeout=3)

        assert improve("task", {"ok": True, "output": "{{ 1+1 }}"}).json() == {"output": "{{ 1+1 }}"}
        jinja = "{{ states('sensor.room') }}" + "x" * 6000
        assert improve("task", {"ok": True, "output": jinja}, text=jinja).json() == {"output": jinja}
        assert improve("task", {"ok": True, "output": "x" * 3001}).status_code == 409
        assert improve("prompt", {"ok": True, "output": " "}).status_code == 409
        assert improve("prompt", {"ok": False, "error": "unavailable"}).status_code == 409
        assert improve("task", {"ok": True, "output": "Call me tomorrow."}).json() == {"output": "Call me tomorrow."}
        value = "🌐" * 8000
        assert improve("prompt", {"ok": True, "output": value},
                       text=value, instructions="🙂" * 2000).json() == {"output": value}
