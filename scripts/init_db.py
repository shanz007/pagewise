"""Create the extension, table and indexes: python -m scripts.init_db"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from app.db import connect  # noqa: E402


def main() -> None:
    sql_dir = Path(__file__).resolve().parent.parent / "sql"
    with connect(register=False) as conn:
        for path in sorted(sql_dir.glob("*.sql")):  # 001_..., 002_... in order; all re-runnable
            conn.execute(path.read_text())
            print(f"applied {path.name}")
    print("Database ready.")


if __name__ == "__main__":
    main()
