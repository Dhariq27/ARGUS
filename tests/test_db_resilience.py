"""Database connection settings and behaviour when the database is unreachable (no real database needed)."""
import os

from fastapi.testclient import TestClient

from app.database import session as S


def test_postgres_engine_fails_fast_and_disables_prepared_statements(monkeypatch):
    captured = {}
    real_create_engine = S.create_engine

    def fake_create_engine(url, **kw):
        captured["url"], captured["kw"] = url, kw
        return real_create_engine(os.environ["DATABASE_URL"])   # a harmless engine for the rest of init

    monkeypatch.setattr(S, "create_engine", fake_create_engine)
    monkeypatch.setattr(S.Base.metadata, "create_all", lambda *_a, **_k: None)
    try:
        S.init_engine("postgresql://user:secret@db.example.com:6543/postgres")
    finally:
        monkeypatch.undo()
        S.init_engine(os.environ["DATABASE_URL"])                 # restore the isolated test database
    assert captured["url"].startswith("postgresql+psycopg://")   # psycopg 3 driver, not psycopg2
    args = captured["kw"]["connect_args"]
    assert args["connect_timeout"] <= 10 and args["prepare_threshold"] is None


def test_health_checks_database_once_and_reports_it_down(monkeypatch):
    from app.api import routes
    from app.main import app
    calls = []
    monkeypatch.setattr(routes, "db_healthy", lambda: calls.append(1) or False)
    with TestClient(app) as c:
        h = c.get("/api/health").json()
    assert (h["status"], h["database"]) == ("degraded", False)
    assert len(calls) == 1
    assert "secret" not in str(h) and "://" not in str(h)       # never exposes the connection URL
