"""Database connection helpers (Postgres + pgvector, e.g. Supabase)."""
import os

import psycopg
from pgvector.psycopg import register_vector
from dotenv import load_dotenv

load_dotenv()

def get_database_url() -> str:
    """Read DATABASE_URL from the environment, or from Streamlit secrets when hosted."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            import streamlit as st

            url = st.secrets.get("DATABASE_URL")
        except Exception:
            url = None
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env (local) "
            "or add it to Streamlit secrets (hosted)."
        )
    return url


def connect(register: bool = True) -> psycopg.Connection:
    # prepare_threshold=None: required for Supabase's transaction pooler (no prepared statements).
    conn = psycopg.connect(get_database_url(), prepare_threshold=None, autocommit=True)
    if register:
        register_vector(conn)
    return conn
