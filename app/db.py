"""Database engine and session factory (SQLite in WAL mode)."""

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app import storage
from app.config import Settings
from app.models import Base


def make_engine(settings: Settings) -> Engine:
    engine = create_engine(
        f"sqlite:///{storage.db_path(settings)}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    # shortcut: create_all instead of migrations; add Alembic once the schema changes post-release.
    Base.metadata.create_all(engine)
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
