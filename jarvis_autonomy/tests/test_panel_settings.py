from dataclasses import replace
from pathlib import Path
from fastapi.testclient import TestClient

from jarvis_api.credentials import provision_credentials
from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from test_prompts import take

PANEL = {"X-Remote-User-Id": "tester", "X-Jarvis-Panel": "1"}
TOKEN = "t"*43


def test_automatic_credentials_stable(tmp_path):
    config = Settings(data_dir=tmp_path, automatic_credentials=True)
    first = provision_credentials(config)
    assert len({first.bridge_token, first.task_token, first.mcp_token}) == 3
    assert all(len(token) == 43 for token in (first.bridge_token, first.task_token, first.mcp_token))
    assert provision_credentials(config) == first
    assert (tmp_path / "credentials.json").stat().st_mode & 0o777 == 0o600
    assert provision_credentials(replace(config, automatic_credentials=False)).bridge_token is None


def test_shared_settings_migration_revocation_and_policy(tmp_path):
    config = Settings(data_dir=tmp_path, task_token=TOKEN, bridge_token="b"*43)
    app = create_app(config)
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        bridge = {"Authorization": "Bearer "+TOKEN, "X-Jarvis-Instance": app.state.instance_id}
        assert client.get("/api/v1/settings", headers=PANEL).json()["configured"] is False
        assert client.put("/api/v1/settings", headers=PANEL, json={}).status_code == 403
        assert client.get("/api/v1/bridge/settings").status_code == 401
        initial = {"conversation_agent":"conversation.jarvis","allowed_event_entities":["sensor.temperature"]}
        settings = client.put("/api/v1/bridge/settings",headers=bridge,json=initial).json()
        assert settings["revision"] == 1 and settings["templates_enabled"] is True
        assert client.put("/api/v1/bridge/settings",headers=bridge,json={}).json() == settings
        assert client.put("/api/v1/bridge/settings/entities",headers=bridge,json={"entities":[{"entity_id":"sensor.temperature","name":"Temperature"}]}).status_code == 204
        assert client.get("/api/v1/settings/entities",headers=PANEL).json()["connected"]
        inventory = {"default_agent":"conversation.jarvis","targets":["conversation.jarvis"],"event_entities":["sensor.temperature"],"templates_enabled":True}
        assert client.put("/api/v1/bridge/dispatch/targets",headers=bridge,json=inventory).status_code == 204
        assert client.patch("/api/v1/settings",headers=PANEL,json={"revision":1,"allowed_event_entities":[]}).json()["revision"] == 2
        assert client.patch("/api/v1/settings",headers=PANEL,json={"revision":1,"conversation_agent":None}).status_code == 409
        assert client.put("/api/v1/bridge/dispatch/targets",headers=bridge,json=inventory).status_code == 204
        assert client.get("/api/v1/tasks/targets",headers=PANEL).json()["event_entities"] == []
        assert client.put("/api/v1/bridge/settings/policy",headers=bridge,json={"mcp_allow_prompts":True,"daily_ai_limit":4}).status_code == 401
        assert client.put("/api/v1/settings/policy",headers=PANEL,json={"mcp_allow_prompts":True,"daily_ai_limit":4}).json()["daily_ai_limit"] == 4
        status=client.get("/api/v1/bridge/status",headers={"Authorization":"Bearer "+"b"*43}).json()
        assert status["stats"]["active_tasks"] == 0
        assert "bridge_token" not in str(status)
    with TestClient(create_app(config),client=("172.30.32.2",1234)) as client:
        assert client.get("/api/v1/settings",headers=PANEL).json()["revision"] == 2
        assert client.get("/api/v1/settings/policy",headers=PANEL).json()["daily_ai_limit"] == 4


def test_inline_jinja_handoff_and_plain_text(tmp_path):
    app = create_app(Settings(data_dir=tmp_path,task_token=TOKEN))
    with TestClient(app, client=("172.30.32.2",1234)) as client:
        bridge = {"Authorization":"Bearer "+TOKEN,"X-Jarvis-Instance":app.state.instance_id}
        client.put("/api/v1/bridge/dispatch/targets",headers=bridge,json={"templates_enabled":True})
        for prompt in ("Check the weather","Temperature {{ states('sensor.temperature') }}"):
            task=client.post("/api/v1/tasks",headers=PANEL,json={"name":"Test","schedule":{"kind":"interval","seconds":60},"prompt":prompt}).json()
            path="/api/v1/tasks/"+task["id"]
            assert client.patch(path+"/enabled",headers=PANEL,json={"enabled":True}).status_code == 200
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future=pool.submit(client.post,path+"/runs",headers=PANEL)
                job=take(client,"/api/v1/bridge/dispatch/next",bridge)
                assert (job["template"],job["prompt"]) == ((prompt,None) if "{{" in prompt else (None,prompt))
                assert client.post("/api/v1/bridge/dispatch/"+job["run_id"]+"/result",headers=bridge,json={"ok":True,"output":"OK"}).status_code == 204
                assert future.result(timeout=3).status_code == 201
