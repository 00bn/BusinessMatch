from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_startup_loads_the_embedding_model(monkeypatch) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    calls = []
    sqlite_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    monkeypatch.setattr("app.main.engine", sqlite_engine)
    monkeypatch.setattr("app.main.get_embedder", lambda: calls.append("loaded"))

    with TestClient(app):  # entering the context runs the startup lifespan
        assert calls == ["loaded"]
