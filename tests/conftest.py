import os

import psycopg
import pytest
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from jobradar.config import get_settings
from jobradar.db import schema_sql

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def conn():
    """A real database with empty tables, in a schema of its own that is dropped afterwards."""
    try:
        conn = psycopg.connect(TEST_DATABASE_URL or get_settings().database_url, connect_timeout=3,
                               autocommit=True, row_factory=dict_row)
    except psycopg.OperationalError:
        if TEST_DATABASE_URL:  # CI has to run these tests, a laptop may skip them
            raise
        pytest.skip("no database, start it with: docker compose up -d db")
    conn.execute("create extension if not exists vector")
    conn.execute("drop schema if exists jobradar_test cascade; create schema jobradar_test")
    conn.execute("set search_path to jobradar_test, public")
    conn.execute(schema_sql())
    register_vector(conn)
    yield conn
    conn.execute("drop schema jobradar_test cascade")
    conn.close()
