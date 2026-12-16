"""SQLAlchemy engine factory, session lifecycle, and database health utilities."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from fastapi import Request
from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.config import Settings, get_settings
from backend.app.db.base import Base


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a SQLAlchemy engine configured for PostgreSQL or SQLite."""
    is_sqlite = database_url.startswith("sqlite")
    if is_sqlite:
        connect_args = {"check_same_thread": False}
        kwargs: dict = {"connect_args": connect_args, "echo": echo}
        if database_url in {"sqlite://", "sqlite:///:memory:"}:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(database_url, **kwargs)

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


class DatabaseManager:
    """Holds engine and sessionmaker bound to a configuration."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.engine = create_db_engine(
            self.settings.effective_database_url,
            echo=self.settings.db_echo,
        )
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )

    def create_all(self) -> None:
        """Create tables in local development or test databases."""
        Base.metadata.create_all(bind=self.engine)

    def drop_all(self) -> None:
        """Drop all tables (test teardown only)."""
        Base.metadata.drop_all(bind=self.engine)

    @contextmanager
    def session_scope(self) -> Generator[Session, None, None]:
        """Provide a transactional database session scope."""
        session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def check_health(self) -> bool:
        """Execute a lightweight connectivity probe."""
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def pool_diagnostics(self) -> dict[str, object]:
        """Return database dialect, connection pool class/status, and live schema table count."""
        pool = self.engine.pool
        pool_status = pool.status() if callable(getattr(pool, "status", None)) else "unavailable"
        try:
            live_tables = inspect(self.engine).get_table_names()
            live_table_count = len(live_tables)
        except Exception:
            live_table_count = 0
        return {
            "connected": self.check_health(),
            "dialect": self.engine.dialect.name,
            "pool_class": pool.__class__.__name__,
            "pool_status": pool_status,
            "live_table_count": live_table_count,
            "registered_metadata_tables": len(Base.metadata.tables),
        }


_default_manager: DatabaseManager | None = None


def get_db_manager() -> DatabaseManager:
    global _default_manager
    if _default_manager is None:
        _default_manager = DatabaseManager()
    return _default_manager


def get_db(request: Request) -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    manager = getattr(request.app.state, "db_manager", None) or get_db_manager()
    session = manager.SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
