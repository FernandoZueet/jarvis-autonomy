from fastapi.testclient import TestClient
from jarvis_api.main import create_app
from jarvis_api.settings import Settings

PANEL = {"X-Remote-User-Id": "tester", "X-Jarvis-Panel": "1"}
TOKEN = "t" * 43


def test_stats_authenticated(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        assert client.get("/api/v1/stats").status_code == 401
        assert client.get("/api/v1/bridge/stats").status_code == 401
        expected = {"active_tasks": 0, "next_execution": None, "failed_tasks": 0,
                    "memory_count": 0, "unread_news": 0, "active_feeds": 0, "prompt_count": 0}
        assert client.get("/api/v1/stats", headers=PANEL).json() == expected
        bridge = {"Authorization": "Bearer " + TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        assert client.get("/api/v1/bridge/stats", headers=bridge).json() == expected
        assert client.post("/api/v1/prompts", headers=PANEL, json={
            "slug": "hello", "name": "Hello", "template": "Hello"}).status_code == 201
        assert client.post("/api/v1/memory", headers=PANEL, json={
            "title": "Memory", "content": "Example"}).status_code == 201
        stats = client.get("/api/v1/stats", headers=PANEL).json()
        assert stats["memory_count"] == 1 and stats["prompt_count"] == 1


def test_upcoming_tasks_only_enabled_sorted_and_bounded(tmp_path):
    from sqlalchemy import update
    from jarvis_api.tasks.models import Interval, TaskDefinition
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        store = app.state.task_service.store
        tasks = [store.create(TaskDefinition(name=name, schedule=Interval(seconds=60), handler="system.record"), 1800000000, enabled=enabled)
                 for name, enabled in [("Later", True), ("Earlier", True), ("Disabled", False)]]
        with store.engine.begin() as conn:
            conn.execute(update(store.tasks).where(store.tasks.c.id == tasks[0].id).values(next_run=1800000200))
            conn.execute(update(store.tasks).where(store.tasks.c.id == tasks[1].id).values(next_run=1800000100))
        assert client.get("/api/v1/tasks/upcoming").status_code == 401
        response = client.get("/api/v1/tasks/upcoming", headers=PANEL, params={"limit": 1})
        assert response.status_code == 200
        assert response.json() == [{"id": tasks[1].id, "name": "Earlier", "next_run": 1800000100}]
        assert [item["name"] for item in client.get("/api/v1/tasks/upcoming", headers=PANEL).json()] == ["Earlier", "Later"]
        assert client.get("/api/v1/tasks/upcoming", headers=PANEL, params={"limit": 51}).status_code == 422
