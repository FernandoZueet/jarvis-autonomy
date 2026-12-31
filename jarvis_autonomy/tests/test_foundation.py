"""Foundation tests: access boundary, migration repeatability and health."""
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from jarvis_api.database import initialize_database, make_engine
from jarvis_api.main import create_app
from jarvis_api.settings import Settings

def test_database_migrates_twice(tmp_path: Path) -> None:
    initialize_database(tmp_path)
    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    try:
        assert {"users", "roles", "permissions", "user_roles", "role_permissions", "api_keys", "audit_logs", "alembic_version"} <= set(inspect(engine).get_table_names())
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0009_news_daily_cleanup"
            assert connection.exec_driver_sql("PRAGMA journal_mode").scalar_one() == "wal"
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 0
    finally:
        engine.dispose()

def test_ingress_health(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, static_dir=tmp_path / "missing"))
    with TestClient(app, client=("172.30.32.2", 5000)) as client:
        result = client.get("/api/v1/health")
        assert result.status_code == 200
        assert result.json() == {"status": "ok", "version": "0.14.0", "phase": "autonomy"}
        assert result.headers["x-content-type-options"] == "nosniff"

def test_direct_connection_and_header_spoof_rejected(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app, client=("192.168.1.5", 5000)) as client:
        result = client.get("/api/v1/health", headers={"X-Forwarded-For": "172.30.32.2", "X-Ingress-Path": "/test/"})
        assert result.status_code == 403

def test_development_loopback_only(tmp_path: Path) -> None:
    app = create_app(Settings(mode="development", data_dir=tmp_path))
    with TestClient(app, client=("127.0.0.1", 5000)) as client:
        assert client.get("/api/v1/health").status_code == 200
    with TestClient(app, client=("192.168.1.5", 5000)) as client:
        assert client.get("/api/v1/health").status_code == 403

def test_static_and_api_coexist(tmp_path: Path) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<h1>Jarvis</h1>", encoding="utf-8")
    app = create_app(Settings(data_dir=tmp_path / "db", static_dir=static))
    with TestClient(app, client=("172.30.32.2", 5000)) as client:
        assert "Jarvis" in client.get("/").text
        assert client.get("/api/v1/health").status_code == 200


def test_bridge_is_opt_in_and_token_protected(tmp_path: Path) -> None:
    token = "x" * 43  # Test fixture only, never used as an actual credential.
    disabled = create_app(Settings(data_dir=tmp_path))
    with TestClient(disabled, client=("172.30.32.1", 5000)) as client:
        assert client.get("/api/v1/bridge/status").status_code == 404

    app = create_app(Settings(data_dir=tmp_path, bridge_token=token))
    with TestClient(app, client=("172.30.32.1", 5000)) as client:
        assert client.get("/api/v1/bridge/status").status_code == 401
        assert client.get("/api/v1/bridge/status", headers={"Authorization": "Bearer incorrect"}).status_code == 401
        result = client.get("/api/v1/bridge/status", headers={"Authorization": f"Bearer {token}"})
        assert result.status_code == 200
        assert result.json()["api_version"] == 1
        assert result.json()["instance_id"] == initialize_database(tmp_path)
        assert client.get("/api/v1/health", headers={"Authorization": f"Bearer {token}"}).status_code == 403
        assert client.post("/api/v1/bridge/status", headers={"Authorization": f"Bearer {token}"}).status_code == 405


def test_installation_identity_persists(tmp_path: Path) -> None:
    from uuid import UUID
    first = initialize_database(tmp_path)
    assert str(UUID(first)) == first
    assert initialize_database(tmp_path) == first
    assert initialize_database(tmp_path / "other") != first


def test_upgrade_from_phase_two_preserves_data(tmp_path: Path) -> None:
    from alembic import command
    from alembic.config import Config
    engine = make_engine(tmp_path / "jarvis.db")
    try:
        with engine.connect() as conn:
            config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
            config.attributes["connection"] = conn
            command.upgrade(config, "0002_installation_identity")
            original = conn.exec_driver_sql("SELECT instance_id FROM installation").scalar_one()
            conn.exec_driver_sql("INSERT INTO users (id, display_name) VALUES ('existing', 'Existing user')")
            conn.commit()
        assert initialize_database(tmp_path) == original
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT display_name FROM users WHERE id = 'existing'").scalar_one() == "Existing user"
            assert {"tasks", "task_runs"} <= set(inspect(conn).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_disables_legacy_script_preserves_history(tmp_path: Path) -> None:
    import json
    from alembic import command
    from alembic.config import Config
    engine = make_engine(tmp_path / "jarvis.db")
    try:
        with engine.connect() as conn:
            config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
            config.attributes["connection"] = conn
            command.upgrade(config, "0004_mcp_policy")
            definition = {"name": "Legacy", "schedule": {"kind": "interval", "seconds": 60},
                          "handler": "ha.script", "payload": {"script": "script.test"}}
            conn.exec_driver_sql(
                "INSERT INTO tasks (id,definition,enabled,next_run,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                ("legacy", json.dumps(definition), 1, 100, 0, 0))
            conn.exec_driver_sql(
                "INSERT INTO task_runs (id,task_id,started_at,finished_at,status) VALUES (?,?,?,?,?)",
                ("run", "legacy", 0, 1, "succeeded"))
            conn.commit()
        initialize_database(tmp_path)
        with engine.connect() as conn:
            assert tuple(conn.exec_driver_sql("SELECT enabled,next_run FROM tasks WHERE id='legacy'").one()) == (0,None)
            assert tuple(conn.exec_driver_sql("SELECT status,output FROM task_runs WHERE id='run'").one()) == ("succeeded",None)
    finally:
        engine.dispose()


def test_standalone_container_preserves_configured_credentials(monkeypatch, tmp_path):
    from unittest.mock import patch
    from jarvis_api import bootstrap

    monkeypatch.setenv("JARVIS_MODE", "development")
    monkeypatch.delenv("JARVIS_BRIDGE_TOKEN", raising=False)
    monkeypatch.setenv("JARVIS_TASK_TOKEN", "t"*43)
    monkeypatch.delenv("SUPERVISOR_SOCKET", raising=False)
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    with patch.object(bootstrap.Path, "exists", return_value=False), patch.object(bootstrap.os, "execvpe") as launch:
        bootstrap.main()
        env = launch.call_args.args[2]
        assert "JARVIS_BRIDGE_TOKEN" not in env
        assert env["JARVIS_TASK_TOKEN"] == "t"*43
    settings = Settings(mode="development", data_dir=tmp_path, task_token=env["JARVIS_TASK_TOKEN"])
    with TestClient(create_app(settings), client=("172.18.0.5", 5000)) as client:
        state = client.get("/api/v1/bridge/status", headers={"Authorization": "Bearer " + "t"*43})
        assert state.status_code == 200
        native = {"Authorization": "Bearer " + "t"*43, "X-Jarvis-Instance": state.json()["instance_id"]}
        assert client.get("/api/v1/bridge/stats", headers=native).status_code == 200
        assert client.get("/api/v1/bridge/stats", headers={**native, "Authorization": "Bearer " + "b"*43}).status_code == 401
        assert client.get("/api/v1/health", headers=native).status_code == 403


def test_template_editor_style_nonce(tmp_path):
    import re
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text('<meta name="jarvis-editor-nonce" content="">', encoding="utf-8")
    app = create_app(Settings(mode="development", data_dir=tmp_path / "db", static_dir=static))
    with TestClient(app, client=("127.0.0.1", 5000)) as client:
        first = client.get("/")
        second = client.get("/index.html")
        for response in (first, second):
            nonce = re.search(r'content="([A-Za-z0-9_-]+)"', response.text).group(1)
            assert f"style-src 'self' 'nonce-{nonce}'" in response.headers["Content-Security-Policy"]
            assert "unsafe-inline" not in response.headers["Content-Security-Policy"]
        assert first.text != second.text
        assert "nonce-" not in client.get("/api/v1/health").headers["Content-Security-Policy"]
