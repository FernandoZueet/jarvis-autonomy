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
