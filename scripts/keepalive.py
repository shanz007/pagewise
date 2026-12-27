"""Tiny query so a free Supabase project is not paused for inactivity."""
import os

import psycopg

with psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None) as conn:
    count = conn.execute("select count(*) from chunks").fetchone()[0]
print(f"keepalive ok, {count} chunks")
