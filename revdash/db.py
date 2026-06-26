"""Database engine/session management. SQLite file lives in the gitignored data/ dir."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import DB_PATH, ensure_data_dir
from .models import Base

_engine: Engine | None = None
_SessionFactory: sessionmaker | None = None


def get_engine(db_path: Path | str | None = None) -> Engine:
    global _engine, _SessionFactory
    if _engine is not None and db_path is None:
        return _engine
    if db_path is None:
        ensure_data_dir()
        url = f"sqlite:///{DB_PATH}"
    else:
        url = f"sqlite:///{db_path}"
    engine = create_engine(url, future=True)
    if db_path is None:
        _engine = engine
        _SessionFactory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    return engine


def init_db(db_path: Path | str | None = None) -> Engine:
    """Create tables if they don't exist. Idempotent — safe on every startup."""
    engine = get_engine(db_path)
    Base.metadata.create_all(engine)
    return engine


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    """Transactional session context manager."""
    global _SessionFactory
    if engine is not None:
        factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    else:
        if _SessionFactory is None:
            init_db()
        factory = _SessionFactory  # type: ignore[assignment]
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
