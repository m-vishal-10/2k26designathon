"""Database engine, session factory and lightweight migration support."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

log = logging.getLogger("sentinel.db")


class Base(DeclarativeBase):
    pass


_settings = get_settings()
engine = create_engine(
    _settings.database_url,
    connect_args={"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {},
    future=True,
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver hook
    if _settings.database_url.startswith("sqlite"):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Migrations: ordered, idempotent steps tracked in a schema_version table.
# Version 1 creates the full schema from the ORM models. Later schema changes
# are appended as new (version, description, fn) entries.
# ---------------------------------------------------------------------------

def _m001_initial(conn) -> None:
    from app.models import entities  # noqa: F401  (register models)
    Base.metadata.create_all(bind=conn)


def _m002_indexes(conn) -> None:
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_device_device_id ON device_records (device_id)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_device_ip ON device_records (ip_address)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_sessions_created ON onboarding_sessions (created_at)"))


MIGRATIONS: list[tuple[int, str, Callable]] = [
    (1, "initial schema", _m001_initial),
    (2, "lookup indexes for velocity queries", _m002_indexes),
]


def current_version() -> int:
    with engine.connect() as conn:
        if not inspect(conn).has_table("schema_version"):
            return 0
        row = conn.execute(text("SELECT MAX(version) FROM schema_version")).scalar()
        return int(row or 0)


def init_db() -> int:
    """Apply pending migrations. Returns the resulting schema version."""
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER PRIMARY KEY, description TEXT, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)"))
        applied = {r[0] for r in conn.execute(text("SELECT version FROM schema_version"))}
        for version, description, fn in MIGRATIONS:
            if version in applied:
                continue
            log.info("Applying migration %s: %s", version, description)
            fn(conn)
            conn.execute(text("INSERT INTO schema_version (version, description) VALUES (:v, :d)"),
                         {"v": version, "d": description})
    return current_version()


def reset_db() -> None:
    from app.models import entities  # noqa: F401
    with engine.begin() as conn:
        Base.metadata.drop_all(bind=conn)
        conn.execute(text("DROP TABLE IF EXISTS schema_version"))
    init_db()
