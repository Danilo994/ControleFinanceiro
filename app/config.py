"""Configuração lida de variáveis de ambiente (arquivo .env)."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_driver: str
    db_trust_cert: bool
    admin_user: str | None
    admin_password: str | None
    secret_key: str


def _secret_key(env) -> str:
    """Chave para assinar o cookie de login. Sem APP_SECRET_KEY, deriva da senha do banco."""
    if env("APP_SECRET_KEY"):
        return env("APP_SECRET_KEY")
    seed = f"{env('DB_PASSWORD', '')}|{env('DATABASE_URL', '')}|controle-financeiro"
    return hashlib.sha256(seed.encode()).hexdigest()


@lru_cache
def get_settings() -> Settings:
    env = os.environ.get
    return Settings(
        # DATABASE_URL (opcional) sobrescreve as variáveis DB_* — usado nos testes
        database_url=env("DATABASE_URL") or None,
        db_host=env("DB_HOST", "localhost"),
        db_port=int(env("DB_PORT", "1433")),
        db_name=env("DB_NAME", "financas"),
        db_user=env("DB_USER", "sa"),
        db_password=env("DB_PASSWORD", ""),
        db_driver=env("DB_DRIVER", "ODBC Driver 18 for SQL Server"),
        db_trust_cert=env("DB_TRUST_CERT", "yes").lower() in ("1", "yes", "true"),
        admin_user=env("APP_ADMIN_USER") or None,
        admin_password=env("APP_ADMIN_PASSWORD") or None,
        secret_key=_secret_key(env),
    )
