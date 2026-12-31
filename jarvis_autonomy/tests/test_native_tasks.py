"""Bridge scope and complete native dispatch lifecycle."""
from concurrent.futures import ThreadPoolExecutor
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from jarvis_api.tasks.dispatch import PromptDispatch
from jarvis_api.tasks.models import Interval, TaskDefinition, Task, Run
from jarvis_api.tasks.store import TaskConflict

BASE = "/api/v1/bridge/tasks"
NEXT = "/api/v1/bridge/dispatch/next"
STATUS = "s" * 43
TOKEN = "t" * 43
BODY = {"name": "AI prompt", "schedule": {"kind": "interval", "seconds": 60},
        "prompt": "Check the weather"}


def test_tokens_and_shared_panel_permissions(tmp_path):
    with pytest.raises(ValueError):
        Settings(bridge_token=STATUS, task_token=STATUS)
    config = Settings(data_dir=tmp_path, bridge_token=STATUS, task_token=TOKEN)
    app = create_app(config)
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        status = client.get("/api/v1/bridge/status", headers={"Authorization": "Bearer " + STATUS}).json()
        headers = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": status["instance_id"]}
        assert client.get(BASE, headers={"Authorization": "Bearer " + STATUS}).status_code == 401
        assert client.get(BASE, headers={**headers, "X-Jarvis-Instance": "wrong"}).status_code == 403
        assert client.get("/api/v1/bridge/status", headers=headers).status_code == 200
        panel = {"X-Remote-User-Id": "user-a", "X-Jarvis-Panel": "1"}
        assert client.post("/api/v1/tasks", json=BODY, headers=panel).status_code == 201
        assert client.post(BASE, json={**BODY, "script": "lock.unlock"}, headers=headers).status_code == 422
        task = client.post(BASE, json=BODY, headers=headers).json()
        path = "/api/v1/tasks/" + task["id"]
        assert not task["enabled"] and task["definition"]["handler"] == "ha.prompt"
        assert client.patch(path + "/enabled", json={"enabled": True}, headers=panel).status_code == 200
        assert client.put(BASE + "/" + task["id"], json={"name": "Convert", "schedule": BODY["schedule"]}, headers=headers).status_code == 409
        assert client.delete(path, headers=panel).status_code == 204
        assert client.post(NEXT, headers=headers).status_code == 204


def test_manual_dispatch_is_delivered_once_and_acknowledged(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.1", 1234)) as client:
        headers = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        task = client.post(BASE, headers=headers, json=BODY).json()
        path = BASE + "/" + task["id"]
        client.patch(path + "/enabled", headers=headers, json={"enabled": True})
        # Let the scheduler's empty-queue check finish before manual dispatch.
        time.sleep(0.1)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(client.post, path + "/runs", headers=headers)
            job = None
            for _ in range(100):
                response = client.post(NEXT, headers=headers)
                if response.status_code == 200:
                    job = response.json()
                    break
                if pending.done():
                    break
                time.sleep(0.02)
            assert job is not None, pending.result(timeout=2).text if pending.done() else "No job"
            assert job["prompt"] == "Check the weather"
            assert client.post(NEXT, headers=headers).status_code == 204
            ack = f"/api/v1/bridge/dispatch/{job['run_id']}/result"
            assert client.post(ack, headers=headers, json={"ok": True, "output": "It is sunny."}).status_code == 204
            assert pending.result(timeout=3).json()["output"] == "It is sunny."
            assert client.post(ack, headers=headers, json={"ok": True}).status_code == 409
        run = client.get(path + "/runs", headers=headers).json()[0]
        assert run["status"] == "succeeded"
        assert run["output"] == "It is sunny."


def test_disabled_bridge_and_uncertain_dispatch():
    async def exercise():
        definition = TaskDefinition(name="Test", schedule=Interval(seconds=60),
                                    handler="ha.prompt", payload={"prompt": "Test prompt"})
        task = Task(id="task", definition=definition, enabled=True, next_run=100, created_at=0, updated_at=0)
        run = Run(id="run", task_id="task", scheduled_at=None, started_at=0, finished_at=None,
                  status="running", detail=None)
        with pytest.raises(TaskConflict):
            await PromptDispatch(False).execute(task, run)
        dispatch = PromptDispatch(True)
        future = asyncio.create_task(dispatch.execute(task, run))
        await asyncio.sleep(0)
        assert dispatch.take() is not None
        future.cancel()
        with pytest.raises(asyncio.CancelledError):
            await future
        assert dispatch.take() is None
    asyncio.run(exercise())


def test_destination_inventory_and_satellite_validation(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        headers = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        panel = {"X-Remote-User-Id": "user-a", "X-Jarvis-Panel": "1"}
        inventory = {"default_agent": "conversation.default", "targets": ["assist_satellite.office"], "templates_enabled": False, "default_ai_task": None, "event_entities": []}
        assert client.put("/api/v1/bridge/dispatch/targets", json=inventory, headers=headers).status_code == 204
        assert client.get("/api/v1/tasks/targets", headers=panel).json() == {key: value for key, value in inventory.items() if key != "default_ai_task"}
        assert client.post(BASE, json={**BODY, "target": "assist_satellite.office"}, headers=headers).status_code == 422
        task = client.post(BASE, json={**BODY, "target": "assist_satellite.office", "message": "Hello"}, headers=headers)
        assert task.status_code == 201
        assert task.json()["definition"]["payload"] == {"prompt": BODY["prompt"], "target": "assist_satellite.office", "message": "Hello"}
        assert client.post(BASE, json={**BODY, "target": "script.test"}, headers=headers).status_code == 422
