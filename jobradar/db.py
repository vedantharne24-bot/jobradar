from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import get_settings

SCHEMA = Path(__file__).with_name("schema.sql")
CONNECT = {"prepare_threshold": None}  # prepared statements don't survive a connection pooler like Neon's


def schema_sql() -> str:
    return SCHEMA.read_text(encoding="utf-8").replace("{dim}", str(get_settings().embed_dim))


def init_db(url: str | None = None) -> None:
    with psycopg.connect(url or get_settings().database_url, autocommit=True) as conn:
        conn.execute(schema_sql())


def connect(url: str | None = None) -> psycopg.Connection:
    conn = psycopg.connect(url or get_settings().database_url, row_factory=dict_row, **CONNECT)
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
        # hosted databases go to sleep and drop idle connections, so test one before using it
        check=ConnectionPool.check_connection,
        kwargs=CONNECT,
        open=True,
    )
