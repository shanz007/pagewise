import io

from reportlab.pdfgen import canvas

from app.pdf_utils import count_pages_bytes, load_pdf_bytes, split_pages


def _pdf(pages=3):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for p in range(pages):
        c.drawString(72, 750, f"Page {p + 1}. " + "Semantic search finds passages by meaning. " * 40)
        c.showPage()
    c.save()
    return buf.getvalue()


def test_pages_and_chunks_keep_metadata():
    data = _pdf()
    assert count_pages_bytes(data) == 3
    chunks = split_pages(load_pdf_bytes(data, "paper.pdf"))
    assert len(chunks) >= 3
    assert {c.metadata["source"] for c in chunks} == {"paper.pdf"}
    assert {c.metadata["page"] for c in chunks} == {0, 1, 2}
    assert all("\x00" not in c.page_content for c in chunks)


def test_active_content_detection():
    from app.pdf_utils import has_active_content

    assert not has_active_content(_pdf())
    assert has_active_content(b"%PDF-1.4 /S /JavaScript /JS (x)")
    assert has_active_content(b"<< /Type /Action /S /Launch >>")
    assert not has_active_content(b"/JSONData")  # not a false positive
