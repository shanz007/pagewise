"""Manage access tokens.

  python -m scripts.tokens create "Dr Example" --days 30 [--max-file-mb 5] [--max-pages 30]
  python -m scripts.tokens list
  python -m scripts.tokens revoke 3
"""
import argparse
import secrets

from dotenv import load_dotenv

load_dotenv()

from app.db import connect  # noqa: E402
from app.uploads import _purge, hash_token  # noqa: E402


def create(args) -> None:
    raw = "pw_" + secrets.token_urlsafe(24)
    with connect(register=False) as conn:
        conn.execute(
            """insert into access_tokens (label, token_hash, max_file_mb, max_pages, expires_at)
               values (%s, %s, %s, %s, now() + make_interval(days => %s))""",
            (args.label, hash_token(raw), args.max_file_mb, args.max_pages, args.days),
        )
    print(f"Token for '{args.label}' (valid {args.days} days):\n\n  {raw}\n")

def list_tokens(_args) -> None:
    with connect(register=False) as conn:
        rows = conn.execute(
            """select id, label, created_at::date, expires_at::date, revoked,
                      last_used_at::timestamp(0), max_file_mb, max_pages
               from access_tokens order by id"""
        ).fetchall()
    print("id | label | created | expires | revoked | last used | max MB | max pages")
    for row in rows:
        print(" | ".join("-" if v is None else str(v) for v in row))


def revoke(args) -> None:
    with connect(register=False) as conn:
        with conn.transaction():
            done = conn.execute(
                "update access_tokens set revoked = true where id = %s returning id", (args.id,)
            ).fetchone()
            if not done:
                raise SystemExit(f"No token with id {args.id}")
            for (upload_id,) in conn.execute(
                "select id from uploads where token_id = %s and deleted_at is null", (args.id,)
            ).fetchall():
                _purge(conn, upload_id)
    print(f"Token {args.id} revoked and its document (if any) deleted.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("create")
    p.add_argument("label")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--max-file-mb", type=int)
    p.add_argument("--max-pages", type=int)
    p.set_defaults(func=create)

    sub.add_parser("list").set_defaults(func=list_tokens)

    p = sub.add_parser("revoke")
    p.add_argument("id", type=int)
    p.set_defaults(func=revoke)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
