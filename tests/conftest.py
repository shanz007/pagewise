import os
from pathlib import Path

import psycopg
import pytest

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"

# Used only when the pgvector extension is not installed (plain Postgres): the quota and
# lifecycle logic under test never reads the vectors, so a float array column is enough.
FALLBACK_CHUNKS = """
create table chunks (
  id bigint generated always as identity primary key,
  source text not null, page int not null, start_index int not null default 0,
  content text not null, embedding float4[] not null, created_at timestamptz not null default now()
);
"""


@pytest.fixture()
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    connection = psycopg.connect(url, autocommit=True, prepare_threshold=None)
    connection.execute("drop schema public cascade")
    connection.execute("create schema public")
    try:
        connection.execute((SQL_DIR / "001_schema.sql").read_text())
    except psycopg.Error:
        connection.execute(FALLBACK_CHUNKS)
    connection.execute((SQL_DIR / "002_private_uploads.sql").read_text())
    yield connection
    connection.close()
