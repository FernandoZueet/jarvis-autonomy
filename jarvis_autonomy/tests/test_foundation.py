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
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001_identity_foundation"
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
        assert result.json() == {"status": "ok", "version": "0.1.0", "phase": "foundation"}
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
