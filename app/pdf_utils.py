"""PDF loading and chunking."""
import re
from io import BytesIO
from pathlib import Path

import pypdf
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import CHUNK_OVERLAP, CHUNK_SIZE


def _clean(text: str) -> str:
    # Postgres text columns cannot contain NUL characters, which some PDFs produce.
    return text.replace("\x00", "").strip()


def _pages(reader: pypdf.PdfReader, source: str) -> list[Document]:
    docs = []
    for i, page in enumerate(reader.pages):
        text = _clean(page.extract_text() or "")
        if text:
            docs.append(Document(page_content=text, metadata={"source": source, "page": i}))
    return docs


def load_pdf_pages(path: Path) -> list[Document]:
    """One Document per non-empty page. `source` is the file name only (no local paths)."""
    return _pages(pypdf.PdfReader(str(path)), path.name)


def load_pdf_bytes(data: bytes, source: str) -> list[Document]:
    return _pages(pypdf.PdfReader(BytesIO(data)), source)


def count_pages_bytes(data: bytes) -> int:
    """Page count without extracting text. Raises ValueError with a user-safe message."""
    try:
        reader = pypdf.PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported.")
        return len(reader.pages)
    except ValueError:
        raise
    except Exception:
        raise ValueError("This file could not be read as a PDF.") from None


def split_pages(docs: list[Document]) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP, add_start_index=True
    )
    return [d for d in splitter.split_documents(docs) if d.page_content.strip()]


# small heuristic checking to track unwanted exections 
_ACTIVE_CONTENT = re.compile(rb"/(JavaScript|JS|Launch|EmbeddedFile|RichMedia)(?![A-Za-z])")

def has_active_content(data: bytes) -> bool:
    return bool(_ACTIVE_CONTENT.search(data))
