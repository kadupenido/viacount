"""Conexão PostgreSQL e criação de schema."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import ROOT

logger = logging.getLogger(__name__)
_SCHEMA_PATH = ROOT / "scripts" / "init_db.sql"


def database_url() -> str | None:
    url = os.getenv("DATABASE_URL", "").strip()
    return url or None


@lru_cache(maxsize=1)
def get_engine() -> Engine | None:
    url = database_url()
    if not url:
        return None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=5,
    )


def ensure_schema(engine: Engine) -> None:
    if not _SCHEMA_PATH.is_file():
        logger.warning("Schema SQL ausente: %s", _SCHEMA_PATH)
        return
    sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    with engine.begin() as conn:
        for statement in _split_sql_statements(sql):
            conn.execute(text(statement))
    logger.info("Schema PostgreSQL verificado")


def _split_sql_statements(sql: str) -> list[str]:
    parts: list[str] = []
    for chunk in sql.split(";"):
        statement = chunk.strip()
        if statement:
            parts.append(statement)
    return parts