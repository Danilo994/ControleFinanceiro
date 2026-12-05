"""Executado antes do Streamlit: cria o banco, aplica migrações e faz o seed.

Uso: python -m app.bootstrap
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.db import build_url, session_scope
from app.seed import seed

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("bootstrap")


def ensure_database(retries: int = 60, delay: float = 2.0) -> None:
    """Espera o SQL Server responder e cria o banco se ele não existir."""
    s = get_settings()
    if s.database_url:  # URL customizada (ex.: SQLite): nada a criar
        return
    if not re.fullmatch(r"[A-Za-z0-9_]+", s.db_name):
        raise ValueError("DB_NAME deve conter apenas letras, números e _")

    engine = create_engine(build_url("master"), isolation_level="AUTOCOMMIT")
    try:
        for attempt in range(1, retries + 1):
            try:
                with engine.connect() as conn:
                    conn.execute(
                        text(f"IF DB_ID(N'{s.db_name}') IS NULL CREATE DATABASE [{s.db_name}]")
                    )
                log.info("Banco '%s' disponível.", s.db_name)
                return
            except DBAPIError as exc:
                if attempt == retries:
                    raise
                log.info("SQL Server indisponível (%s/%s): %s", attempt, retries, exc.orig)
                time.sleep(delay)
    finally:
        engine.dispose()


def run_migrations() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    ensure_database()
    run_migrations()
    s = get_settings()
    with session_scope() as session:
        seed(session, s.admin_user, s.admin_password)
    log.info("Bootstrap concluído.")


if __name__ == "__main__":
    main()
