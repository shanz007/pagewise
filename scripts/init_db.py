"""Create the extension, table and indexes: python -m scripts.init_db"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from app.db import connect  # noqa: E402


def main() -> None:
    sql = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text()
    with connect(register=False) as conn:
        conn.execute(sql)
    print("Database ready.")


if __name__ == "__main__":
    main()
