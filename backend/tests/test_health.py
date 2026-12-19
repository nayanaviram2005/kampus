import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import engine
from app.main import app

client = TestClient(app)


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def test_health_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.skipif(not _database_reachable(), reason="database not set up yet")
def test_health_db_returns_ok():
    response = client.get("/api/health/db")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_db_hides_errors_when_database_is_down(monkeypatch):
    class Broken:
        def connect(self):
            raise SQLAlchemyError("secret connection details")

    monkeypatch.setattr("app.main.engine", Broken())
    response = client.get("/api/health/db")
    assert response.status_code == 503
    assert "secret" not in response.text
