"""Panel task API, identity boundary, CRUD and live test-mode worker."""
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from jarvis_api.main import create_app
from jarvis_api.settings import Settings

BASE = "/api/v1/tasks"
HEADERS = {"X-Remote-User-Id": "ha-test-id", "X-Jarvis-Panel": "1"}
BODY = {"name": "Daily test", "schedule": {"kind": "interval", "seconds": 60}}


@pytest.fixture
def panel(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app, client=("172.30.32.2", 5000), headers=HEADERS) as client:
        yield app, client


def test_crud_and_manual_run(panel):
    app, client = panel
    assert client.get(BASE).json() == []
    created = client.post(BASE, json=BODY)
    assert created.status_code == 201, created.text
    task = created.json()
    path = BASE + "/" + task["id"]
    assert task["enabled"] and task["next_run"] is not None
    assert task["owner_id"] == task["created_by"] == task["updated_by"]
    assert task["definition"]["handler"] == "system.record"
    assert client.get(path).json() == task
    assert not client.patch(path + "/enabled", json={"enabled": False}).json()["enabled"]
    assert client.post(path + "/runs").status_code == 409
    enabled = client.patch(path + "/enabled", json={"enabled": True}).json()
    assert enabled["enabled"] and enabled["next_run"]
    edited = client.put(path, json={**BODY, "name": "Updated"}).json()
    assert edited["next_run"] == enabled["next_run"]
    assert edited["definition"]["name"] == "Updated"
    # The worker may be finishing a concurrent empty-queue check.
    for _ in range(20):
        result = client.post(path + "/runs")
        if result.status_code != 409:
            break
        time.sleep(0.02)
    assert result.status_code == 201, result.text
    run = result.json()
    assert run["status"] == "succeeded" and run["scheduled_at"] is None
    assert client.get(path + "/runs").json() == [run]
    assert client.get(path).json()["next_run"] == enabled["next_run"]
    assert not client.patch(path + "/enabled", json={"enabled": False}).json()["enabled"]
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert client.get(path + "/runs").status_code == 404
    with app.state.engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT action, actor_user_id FROM audit_logs").all()
        assert set(row.action for row in rows) == {"task.create", "task.enable", "task.update", "task.run", "task.disable", "task.delete"}
        assert {row.actor_user_id for row in rows} == {task["owner_id"]}
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM task_runs").scalar_one() == 0


def test_real_worker_executes_due_test_task(panel):
    app, client = panel
    scheduler = app.state.task_service.scheduler
    clock = [int(time.time())]
    scheduler.clock = lambda: clock[0]
    task = client.post(BASE, json=BODY).json()
    path = BASE + "/" + task["id"]
    due = client.patch(path + "/enabled", json={"enabled": True}).json()["next_run"]
    clock[0] = due
    client.portal.call(scheduler.wake)
    for _ in range(50):
        history = client.get(path + "/runs").json()
        if history and history[0]["status"] == "succeeded":
            break
        time.sleep(0.02)
    assert history[0]["status"] == "succeeded"
    assert history[0]["scheduled_at"] == due
    assert client.get(path).json()["next_run"] == due + 60


def test_identity_and_csrf_boundary(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, bridge_token="x" * 43))
    with TestClient(app, client=("172.30.32.2", 5000)) as client:
        assert client.get(BASE).status_code == 401
        assert client.post(BASE, json=BODY, headers={"X-Remote-User-Id": "ha-test-id"}).status_code == 403
        assert client.post(BASE, json=BODY, headers={**HEADERS, "Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.post(BASE, json=BODY, headers=HEADERS).status_code == 201
        with app.state.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE users SET enabled=0")
        assert client.get(BASE, headers=HEADERS).status_code == 403
    with TestClient(app, client=("172.30.32.1", 5000)) as direct:
        headers = {**HEADERS, "Authorization": "Bearer " + "x" * 43, "X-Forwarded-For": "172.30.32.2"}
        assert direct.get("/api/v1/bridge/status", headers=headers).status_code == 200
        assert direct.get(BASE, headers=headers).status_code == 403
        assert direct.post(BASE, json=BODY, headers=headers).status_code == 403


def test_validation_and_pagination(panel):
    _, client = panel
    for body in (
        {**BODY, "handler": "homeassistant.service"},
        {**BODY, "payload": {"service": "lock.unlock"}},
        {**BODY, "enabled": True},
        {**BODY, "name": " "},
        {**BODY, "schedule": {"kind": "cron", "expression": "0 0 31 2 *", "timezone": "UTC"}},
        {**BODY, "schedule": {"kind": "interval", "seconds": 10}},
    ):
        assert client.post(BASE, json=body).status_code == 422
    assert client.post(BASE, content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post(BASE, json={"x": "a" * 33_000}).status_code == 413
    assert client.get(BASE + "?limit=201").status_code == 422
    assert client.get(BASE + "?offset=-1").status_code == 422
    assert client.get(BASE + "/invalid-id").status_code == 422
    assert client.get(BASE + "/" + str(uuid4())).status_code == 404
    assert client.get(BASE).json() == []


def test_local_development_ignores_spoofed_identity(tmp_path):
    app = create_app(Settings(mode="development", data_dir=tmp_path))
    with TestClient(app, client=("127.0.0.1", 5000), headers=HEADERS) as client:
        assert client.post(BASE, json=BODY).status_code == 201
        with app.state.engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT external_subject FROM users").scalar_one() == "development:local"


def test_restart_preserves_tasks_and_bridge_version(tmp_path):
    settings = Settings(data_dir=tmp_path, bridge_token="x" * 43)
    with TestClient(create_app(settings), client=("172.30.32.2", 5000), headers=HEADERS) as client:
        created = client.post(BASE, json=BODY).json()
    app = create_app(settings)
    with TestClient(app, client=("172.30.32.2", 5000), headers=HEADERS) as client:
        assert client.get(BASE).json() == [created]
        assert client.get(BASE + "/" + created["id"] + "/runs").json() == []
    with TestClient(app, client=("172.30.32.1", 5000)) as client:
        result = client.get("/api/v1/bridge/status", headers={"Authorization": "Bearer " + "x" * 43})
        assert result.status_code == 200
        assert result.json()["api_version"] == 1 and result.json()["version"] == "0.14.0"


def test_task_list_filter_sort_and_pagination(panel):
    from sqlalchemy import update
    app, client = panel
    store = app.state.task_service.store
    records = []
    for name, prompt, enabled, next_run in [("Alpha", "weather", True, 1900000200), ("Beta", "weather", True, 1900000100), ("Gamma", "lights", False, None)]:
        task = client.post(BASE, json={**BODY, "name": name, "prompt": prompt}).json()
        records.append(task)
        with store.engine.begin() as conn:
            conn.execute(update(store.tasks).where(store.tasks.c.id == task["id"]).values(enabled=enabled, next_run=next_run))
    result = client.get(BASE, params={"sort_next": True, "search": "weather", "enabled": True, "limit": 1}).json()
    assert [item["definition"]["name"] for item in result] == ["Beta"]
    result = client.get(BASE, params={"sort_next": True, "search": "weather", "enabled": True, "offset": 1, "limit": 1}).json()
    assert [item["definition"]["name"] for item in result] == ["Alpha"]
    result = client.get(BASE, params={"sort_next": True, "after": 1900000150, "before": 1900000300}).json()
    assert [item["definition"]["name"] for item in result] == ["Alpha"]
    assert [item["definition"]["name"] for item in client.get(BASE, params={"enabled": False}).json()] == ["Gamma"]


def test_task_sorting_applies_before_pagination(panel):
    _, client = panel
    for name in ("Zulu", "Alpha", "Mike"):
        assert client.post(BASE, json={**BODY, "name": name}).status_code == 201
    first = client.get(BASE, params={"sort_by": "name", "direction": "asc", "limit": 1}).json()
    second = client.get(BASE, params={"sort_by": "name", "direction": "asc", "limit": 1, "offset": 1}).json()
    assert [first[0]["definition"]["name"], second[0]["definition"]["name"]] == ["Alpha", "Mike"]
    assert client.get(BASE, params={"sort_by": "name", "direction": "desc", "limit": 1}).json()[0]["definition"]["name"] == "Zulu"
    assert client.get(BASE, params={"sort_by": "invalid"}).status_code == 422
