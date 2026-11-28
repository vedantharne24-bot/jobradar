from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import get_settings

SCHEMA = Path(__file__).with_name("schema.sql")


def init_db(url: str | None = None) -> None:
    settings = get_settings()
    sql = SCHEMA.read_text().replace("{dim}", str(settings.embed_dim))
    with psycopg.connect(url or settings.database_url, autocommit=True) as conn:
        conn.execute(sql)


def connect(url: str | None = None) -> psycopg.Connection:
    conn = psycopg.connect(url or get_settings().database_url, row_factory=dict_row)
    register_vector(conn)
    return conn


def _configure(conn: psycopg.Connection) -> None:
    register_vector(conn)
    conn.row_factory = dict_row


def make_pool(url: str | None = None) -> ConnectionPool:
    return ConnectionPool(
        url or get_settings().database_url,
        min_size=1,
        max_size=5,
        configure=_configure,
        open=True,
    )
