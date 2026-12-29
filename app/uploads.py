"""Token-gated private uploads: quotas, one document per user, expiry, feedback.

All functions take an open psycopg connection. Messages in UploadRefused are safe to show.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from app.config import EMBEDDING_DIM
from app.pdf_utils import count_pages_bytes, has_active_content, load_pdf_bytes, split_pages

# Fallbacks; real values live in the `settings` table and can be changed without a redeploy.
DEFAULTS = {
    "daily_upload_limit_global": 10,
    "daily_upload_limit_per_user": 3,
    "max_file_mb": 10,
    "max_pages": 50,
    "max_chunks": 400,
    "retention_days": 7,
    "feedback_per_day": 5,
}

_LOCK_ID = 7_240_001  # serialises quota checks so concurrent uploads cannot overshoot limits
_DAY_START = "date_trunc('day', now() at time zone 'utc') at time zone 'utc'"
_BATCH = 32


class UploadRefused(Exception):
    """A rule or limit stopped the request."""


@dataclass
class Token:
    id: int
    label: str
    max_file_mb: int | None
    max_pages: int | None


@dataclass
class Upload:
    id: int
    filename: str
    pages: int
    chunk_count: int
    created_at: datetime
    expires_at: datetime


# Access codes created by scripts/tokens.py look like "pw_" + 32 URL-safe characters.
_TOKEN_RE = re.compile(r"^pw_[A-Za-z0-9_-]{20,64}$")


def looks_like_token(raw: str) -> bool:
    """Cheap format check, so junk or malicious input never reaches the database."""
    return bool(_TOKEN_RE.fullmatch((raw or "").strip()))


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode()).hexdigest()


def sanitize_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name or "document.pdf").name).strip()
    return (base or "document.pdf")[:100]


def load_settings(conn) -> dict[str, int]:
    settings = dict(DEFAULTS)
    for key, value in conn.execute("select key, value from settings").fetchall():
        if key in settings:
            try:
                settings[key] = int(value)
            except ValueError:
                pass
    return settings


def limits_for(settings: dict[str, int], token: Token) -> tuple[int, int]:
    return (token.max_file_mb or settings["max_file_mb"], token.max_pages or settings["max_pages"])


# ---------- tokens ----------

def verify_token(conn, raw: str) -> Token | None:
    raw = (raw or "").strip()
    if not looks_like_token(raw):
        return None
    row = conn.execute(
        """select id, label, max_file_mb, max_pages from access_tokens
           where token_hash = %s and not revoked and (expires_at is null or expires_at > now())""",
        (hash_token(raw),),
    ).fetchone()
    if not row:
        return None
    conn.execute("update access_tokens set last_used_at = now() where id = %s", (row[0],))
    return Token(*row)


def token_is_valid(conn, token_id: int) -> bool:
    return conn.execute(
        "select 1 from access_tokens where id = %s and not revoked "
        "and (expires_at is null or expires_at > now())",
        (token_id,),
    ).fetchone() is not None


# ---------- uploads ----------

def _purge(conn, upload_id: int) -> None:
    conn.execute("delete from chunks where upload_id = %s", (upload_id,))
    conn.execute(
        "update uploads set deleted_at = now(), filename = '[deleted]' where id = %s", (upload_id,)
    )


def cleanup_expired(conn, token_id: int | None = None) -> int:
    """Delete expired documents (all, or one token's). Returns how many were removed."""
    with conn.transaction():
        ids = [
            r[0]
            for r in conn.execute(
                """select id from uploads
                   where deleted_at is null and expires_at <= now()
                     and (%(t)s::bigint is null or token_id = %(t)s)""",
                {"t": token_id},
            ).fetchall()
        ]
        for upload_id in ids:
            _purge(conn, upload_id)
    return len(ids)


def get_active_upload(conn, token_id: int) -> Upload | None:
    cleanup_expired(conn, token_id)
    row = conn.execute(
        """select id, filename, pages, chunk_count, created_at, expires_at from uploads
           where token_id = %s and deleted_at is null""",
        (token_id,),
    ).fetchone()
    return Upload(*row) if row else None


def daily_usage(conn, token_id: int) -> tuple[int, int]:
    """(uploads today by everyone, uploads today by this token). Deleted uploads count."""
    row = conn.execute(
        f"""select count(*), count(*) filter (where token_id = %s)
            from uploads where created_at >= {_DAY_START}""",
        (token_id,),
    ).fetchone()
    return row[0], row[1]


def delete_upload(conn, token_id: int, upload_id: int) -> bool:
    with conn.transaction():
        owned = conn.execute(
            "select 1 from uploads where id = %s and token_id = %s and deleted_at is null",
            (upload_id, token_id),
        ).fetchone()
        if not owned:
            return False
        _purge(conn, upload_id)
    return True


def reserve_upload(conn, token: Token, settings: dict[str, int],
                   filename: str, size_bytes: int, pages: int) -> int:
    """Check every quota and claim an upload slot atomically. Returns the new upload id."""
    with conn.transaction():
        conn.execute("select pg_advisory_xact_lock(%s)", (_LOCK_ID,))
        cleanup_expired(conn, token.id)
        if conn.execute(
            "select 1 from uploads where token_id = %s and deleted_at is null", (token.id,)
        ).fetchone():
            raise UploadRefused("You already have a document. Delete it before uploading another.")
        used_all, used_user = daily_usage(conn, token.id)
        if used_all >= settings["daily_upload_limit_global"]:
            raise UploadRefused(
                "The daily upload capacity for all users has been reached. "
                "Please try again tomorrow (limits reset at 00:00 UTC)."
            )
        if used_user >= settings["daily_upload_limit_per_user"]:
            raise UploadRefused(
                f"You have used your {settings['daily_upload_limit_per_user']} uploads for today. "
                "Please try again tomorrow (00:00 UTC)."
            )
        return conn.execute(
            """insert into uploads (token_id, filename, size_bytes, pages, expires_at)
               values (%s, %s, %s, %s, now() + make_interval(days => %s)) returning id""",
            (token.id, filename, size_bytes, pages, settings["retention_days"]),
        ).fetchone()[0]


def discard_upload(conn, upload_id: int) -> None:
    """Undo a reserved upload after a failure, so it does not count against the quotas."""
    with conn.transaction():
        conn.execute("delete from chunks where upload_id = %s", (upload_id,))
        conn.execute("delete from uploads where id = %s", (upload_id,))


def store_chunks(conn, upload_id: int, rows: list[tuple]) -> None:
    """rows: (source, page, start_index, content, vector)."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(
                "insert into chunks (source, page, start_index, content, embedding, upload_id) "
                "values (%s, %s, %s, %s, %s, %s)",
                [(s, p, i, c, [float(x) for x in v], upload_id) for s, p, i, c, v in rows],
            )
        conn.execute("update uploads set chunk_count = %s where id = %s", (len(rows), upload_id))


def _default_embed(texts: list[str]) -> list[list[float]]:
    from app.embeddings import get_embeddings

    return get_embeddings().embed_documents(texts)


def process_upload(conn, token: Token, data: bytes, filename: str,
                   progress: Callable[[int, int], None] | None = None,
                   embed_fn: Callable[[list[str]], list[list[float]]] | None = None) -> Upload:
    """Validate, reserve a slot, index the PDF. Raises UploadRefused with a safe message."""
    # Uploads are never allowed without a currently valid access code, whatever the page shows.
    if not token_is_valid(conn, token.id):
        raise UploadRefused("Your access code is no longer valid. Please sign in again.")
    settings = load_settings(conn)
    max_mb, max_pages = limits_for(settings, token)

    if len(data) > max_mb * 1024 * 1024:
        raise UploadRefused(f"The file is larger than the {max_mb} MB limit.")
    if not data.startswith(b"%PDF-"):
        raise UploadRefused("Only PDF files are accepted.")
    if has_active_content(data):
        raise UploadRefused("PDFs that contain scripts or embedded files are not accepted.")
    try:
        n_pages = count_pages_bytes(data)
    except ValueError as exc:
        raise UploadRefused(str(exc)) from None
    if n_pages > max_pages:
        raise UploadRefused(f"The document has {n_pages} pages; the limit is {max_pages}.")

    name = sanitize_filename(filename)
    upload_id = reserve_upload(conn, token, settings, name, len(data), n_pages)
    try:
        chunks = split_pages(load_pdf_bytes(data, name))
        if not chunks:
            raise UploadRefused("No readable text found (scanned PDFs are not supported).")
        if len(chunks) > settings["max_chunks"]:
            raise UploadRefused("This document is too long to index on the free demo.")

        embed = embed_fn or _default_embed
        vectors: list[list[float]] = []
        for i in range(0, len(chunks), _BATCH):
            vectors.extend(embed([c.page_content for c in chunks[i : i + _BATCH]]))
            if progress:
                progress(min(i + _BATCH, len(chunks)), len(chunks))
        if len(vectors[0]) != EMBEDDING_DIM:
            raise ValueError("embedding size mismatch")

        store_chunks(
            conn,
            upload_id,
            [
                (c.metadata["source"], c.metadata["page"], c.metadata.get("start_index", 0),
                 c.page_content, v)
                for c, v in zip(chunks, vectors)
            ],
        )
    except BaseException:  # includes interruptions, so no half-finished upload is left behind
        discard_upload(conn, upload_id)
        raise
    return get_active_upload(conn, token.id)


# ---------- feedback ----------

def add_feedback(conn, token_id: int, message: str) -> None:
    message = (message or "").strip()
    if not message:
        raise UploadRefused("Please write a message first.")
    if len(message) > 2000:
        raise UploadRefused("Please keep feedback under 2000 characters.")
    limit = load_settings(conn)["feedback_per_day"]
    sent = conn.execute(
        f"select count(*) from feedback where token_id = %s and created_at >= {_DAY_START}",
        (token_id,),
    ).fetchone()[0]
    if sent >= limit:
        raise UploadRefused("Daily feedback limit reached. Thank you, and please try again tomorrow.")
    conn.execute("insert into feedback (token_id, message) values (%s, %s)", (token_id, message))
