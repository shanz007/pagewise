"""Index PDFs: python -m scripts.ingest data/   (re-running replaces a file's old chunks)"""
import argparse
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from app.config import EMBEDDING_DIM  # noqa: E402
from app.db import connect  # noqa: E402
from app.embeddings import get_embeddings  # noqa: E402
from app.pdf_utils import load_pdf_pages, split_pages  # noqa: E402

BATCH = 64


def ingest_pdf(conn, path: Path) -> int:
    pages = load_pdf_pages(path)
    chunks = split_pages(pages)
    if not chunks:
        print(f"  no extractable text in {path.name} (scanned PDF?) - skipped")
        return 0

    embeddings = get_embeddings()
    vectors = []
    for i in range(0, len(chunks), BATCH):
        batch = [c.page_content for c in chunks[i : i + BATCH]]
        vectors.extend(embeddings.embed_documents(batch))
        print(f"  embedded {min(i + BATCH, len(chunks))}/{len(chunks)}", end="\r")
    print()

    if len(vectors[0]) != EMBEDDING_DIM:
        raise SystemExit(f"Model gives {len(vectors[0])} dims, schema expects {EMBEDDING_DIM}.")

    rows = [
        (c.metadata["source"], c.metadata["page"], c.metadata.get("start_index", 0), c.page_content, v)
        for c, v in zip(chunks, vectors)
    ]
    with conn.transaction():
        conn.execute("delete from chunks where source = %s", (path.name,))
        with conn.cursor() as cur:
            cur.executemany(
                "insert into chunks (source, page, start_index, content, embedding) "
                "values (%s, %s, %s, %s, %s)",
                rows,
            )
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Index PDFs into the vector database.")
    parser.add_argument("folder", type=Path, help="folder containing .pdf files")
    args = parser.parse_args()

    pdfs = sorted(args.folder.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDF files found in {args.folder}")

    total = 0
    with connect() as conn:
        for pdf in pdfs:
            print(f"{pdf.name}")
            total += ingest_pdf(conn, pdf)
    print(f"Done: {total} chunks from {len(pdfs)} file(s).")


if __name__ == "__main__":
    main()
