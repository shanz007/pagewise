"""Delete expired private uploads: python -m scripts.cleanup  (also keeps a free Supabase awake)"""
from dotenv import load_dotenv

load_dotenv()

from app.db import connect  # noqa: E402
from app.uploads import cleanup_expired  # noqa: E402

with connect(register=False) as conn:
    removed = cleanup_expired(conn)
    left = conn.execute("select count(*) from uploads where deleted_at is null").fetchone()[0]
print(f"cleanup ok: {removed} expired upload(s) removed, {left} active")
