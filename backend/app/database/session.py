"""Engine / session management."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models.tables import Base

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def normalize_url(url: str) -> str:
    """Use the bundled psycopg 3 driver for plain PostgreSQL URLs (e.g. the Supabase `postgresql://...` string);
    SQLAlchemy would otherwise look for psycopg2, which is not installed."""
    if url.startswith("postgresql+psycopg2://"):
        return "postgresql+psycopg://" + url[len("postgresql+psycopg2://"):]
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def init_engine(url: str | None = None) -> Engine:
    """(Re)initialise the global engine. Tests call this with a SQLite URL."""
    global _engine, _SessionLocal
    url = url or settings.database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Add your Supabase PostgreSQL connection string to the project .env.")
    url = normalize_url(url)
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("postgresql"):
        kwargs["connect_args"] = {
            # Fail fast instead of hanging start-up and requests when the database is unreachable.
            "connect_timeout": 6,   # per address; the Supabase pooler resolves to several
            # Supabase's transaction pooler (port 6543) does not support server-side prepared statements.
            "prepare_threshold": None,
        }
    _engine = create_engine(url, **kwargs)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    Base.metadata.create_all(_engine)
    return _engine


def get_engine() -> Engine:
    return _engine or init_engine()


def get_sessionmaker() -> sessionmaker:
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def db_healthy() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
