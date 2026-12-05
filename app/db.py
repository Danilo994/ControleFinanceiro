"""Conexão com o banco (SQLAlchemy)."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def build_url(database: str | None = None) -> URL | str:
    """URL de conexão. `database` permite conectar em outro banco (ex.: master)."""
    s = get_settings()
    if s.database_url:
        return s.database_url
    return URL.create(
        "mssql+pyodbc",
        username=s.db_user,
        password=s.db_password,
        host=s.db_host,
        port=s.db_port,
        database=database or s.db_name,
        query={
            "driver": s.db_driver,
            "Encrypt": "yes",
            "TrustServerCertificate": "yes" if s.db_trust_cert else "no",
        },
    )


@lru_cache
def get_engine() -> Engine:
    return create_engine(build_url(), pool_pre_ping=True)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Abre uma sessão, faz commit no fim ou rollback em caso de erro."""
    session = _session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
