"""Database engine and session helpers."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import Settings, get_settings


class Base(DeclarativeBase):
    pass


_state: dict[str, object] = {}


def _build_engine(settings: Settings):
    url = settings.database_url
    kwargs: dict[str, object] = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url.endswith(".db") or ":memory:" in url:
            settings.data_path  # ensure data dir exists
    else:
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20
    return create_engine(url, **kwargs)


def get_engine(settings: Settings | None = None):
    settings = settings or get_settings()
    engine = _state.get("engine")
    if engine is None:
        engine = _build_engine(settings)
        _state["engine"] = engine
        _state["sessionmaker"] = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    return engine


def get_session_factory(settings: Settings | None = None):
    get_engine(settings)
    return _state["sessionmaker"]  # type: ignore[return-value]


def reset_engine() -> None:
    """Used by tests to bind a new database URL."""
    engine = _state.get("engine")
    if engine is not None:
        engine.dispose()  # type: ignore[attr-defined]
    _state.clear()


def init_db(settings: Settings | None = None) -> None:
    from . import models  # noqa: F401  (register tables)

    engine = get_engine(settings)
    Base.metadata.create_all(bind=engine)


def session_scope() -> Iterator[Session]:
    factory = get_session_factory()
    db: Session = factory()
    try:
        yield db
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    factory = get_session_factory()
    db: Session = factory()
    try:
        yield db
    finally:
        db.close()
