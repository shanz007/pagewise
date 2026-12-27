"""PDF loading and chunking."""
from pathlib import Path

import pypdf
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import CHUNK_OVERLAP, CHUNK_SIZE


def _clean(text: str) -> str:
    # Postgres text columns cannot contain NUL characters, which some PDFs produce.
    return text.replace("\x00", "").strip()


def load_pdf_pages(path: Path) -> list[Document]:
    """One Document per non-empty page. `source` is the file name only (no local paths)."""
    reader = pypdf.PdfReader(str(path))
    docs = []
    for i, page in enumerate(reader.pages):
        text = _clean(page.extract_text() or "")
        if text:
            docs.append(Document(page_content=text, metadata={"source": path.name, "page": i}))
    return docs


def split_pages(docs: list[Document]) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP, add_start_index=True
    )
    return [d for d in splitter.split_documents(docs) if d.page_content.strip()]
