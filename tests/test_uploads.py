import io

import pytest
from reportlab.pdfgen import canvas

from app import uploads as up
from app.config import EMBEDDING_DIM


def make_pdf(pages: int = 2, text: str = "Thermal comfort was measured with surveys. ") -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for _ in range(pages):
        c.drawString(72, 750, text * 20)
        c.showPage()
    c.save()
    return buf.getvalue()


def fake_embed(texts):
    return [[0.01] * EMBEDDING_DIM for _ in texts]


def new_token(conn, label="tester", **cols):
    raw = f"pw_{label}_" + "x" * 30
    conn.execute(
        "insert into access_tokens (label, token_hash, max_file_mb, max_pages, expires_at) "
        "values (%s, %s, %s, %s, now() + interval '30 days')",
        (label, up.hash_token(raw), cols.get("max_file_mb"), cols.get("max_pages")),
    )
    return up.verify_token(conn, raw), raw


def upload(conn, token, data=None, name="paper.pdf", embed=fake_embed):
    return up.process_upload(conn, token, data or make_pdf(), name, embed_fn=embed)


def set_setting(conn, key, value):
    conn.execute("update settings set value = %s where key = %s", (str(value), key))


def test_token_verification(conn):
    token, raw = new_token(conn)
    assert token and token.label == "tester"
    assert up.verify_token(conn, raw + "x") is None
    assert up.verify_token(conn, "") is None
    conn.execute("update access_tokens set revoked = true")
    assert up.verify_token(conn, raw) is None


def test_expired_token_rejected(conn):
    _, raw = new_token(conn)
    conn.execute("update access_tokens set expires_at = now() - interval '1 minute'")
    assert up.verify_token(conn, raw) is None


def test_malformed_codes_are_rejected_without_touching_the_database(conn):
    token, raw = new_token(conn)
    for bad in ["pw_short", "' or 1=1 --", "<script>alert(1)</script>", raw + "!", "x" * 5000, None]:
        assert up.verify_token(conn, bad) is None
    assert up.looks_like_token(raw) and not up.looks_like_token("pw_a b")


def test_upload_refused_when_token_revoked_after_login(conn):
    token, _ = new_token(conn)
    conn.execute("update access_tokens set revoked = true")
    with pytest.raises(up.UploadRefused, match="no longer valid"):
        upload(conn, token)
    assert conn.execute("select count(*) from uploads").fetchone()[0] == 0


def test_pdf_with_scripts_is_refused(conn):
    token, _ = new_token(conn)
    evil = make_pdf() + b"\n% /JavaScript (app.alert(1))"
    with pytest.raises(up.UploadRefused, match="scripts"):
        upload(conn, token, evil)


def test_interrupted_processing_leaves_nothing_behind(conn):
    token, _ = new_token(conn)

    def interrupted(texts):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        upload(conn, token, embed=interrupted)
    assert conn.execute("select count(*) from uploads").fetchone()[0] == 0


def test_only_hash_is_stored(conn):
    _, raw = new_token(conn)
    stored = conn.execute("select token_hash from access_tokens").fetchone()[0]
    assert raw not in stored and len(stored) == 64


def test_successful_upload(conn):
    token, _ = new_token(conn)
    result = upload(conn, token)
    assert result.pages == 2 and result.chunk_count > 0
    count = conn.execute("select count(*) from chunks where upload_id = %s", (result.id,)).fetchone()[0]
    assert count == result.chunk_count
    days = (result.expires_at - result.created_at).days
    assert days == 7


def test_one_document_at_a_time_then_delete(conn):
    token, _ = new_token(conn)
    first = upload(conn, token)
    with pytest.raises(up.UploadRefused, match="already have a document"):
        upload(conn, token)
    assert up.delete_upload(conn, token.id, first.id) is True
    assert conn.execute("select count(*) from chunks where upload_id = %s", (first.id,)).fetchone()[0] == 0
    assert conn.execute("select filename from uploads where id = %s", (first.id,)).fetchone()[0] == "[deleted]"
    assert upload(conn, token) is not None


def test_cannot_delete_someone_elses_upload(conn):
    a, _ = new_token(conn, "a")
    b, _ = new_token(conn, "b")
    doc = upload(conn, a)
    assert up.delete_upload(conn, b.id, doc.id) is False
    assert up.get_active_upload(conn, a.id) is not None


def test_per_user_daily_limit_counts_deleted_uploads(conn):
    set_setting(conn, "daily_upload_limit_per_user", 2)
    token, _ = new_token(conn)
    for _ in range(2):
        doc = upload(conn, token)
        up.delete_upload(conn, token.id, doc.id)
    with pytest.raises(up.UploadRefused, match="uploads for today"):
        upload(conn, token)


def test_global_daily_limit(conn):
    set_setting(conn, "daily_upload_limit_global", 2)
    a, _ = new_token(conn, "a")
    b, _ = new_token(conn, "b")
    c, _ = new_token(conn, "c")
    upload(conn, a)
    upload(conn, b)
    with pytest.raises(up.UploadRefused, match="all users"):
        upload(conn, c)


def test_limits_can_be_changed_in_the_database(conn):
    token, _ = new_token(conn)
    set_setting(conn, "max_pages", 1)
    with pytest.raises(up.UploadRefused, match="limit is 1"):
        upload(conn, token, make_pdf(pages=2))
    set_setting(conn, "max_pages", 50)
    assert upload(conn, token, make_pdf(pages=2))


def test_per_token_override_of_limits(conn):
    token, _ = new_token(conn, max_pages=1)
    with pytest.raises(up.UploadRefused, match="limit is 1"):
        upload(conn, token, make_pdf(pages=2))


def test_file_size_limit(conn):
    token, _ = new_token(conn)
    set_setting(conn, "max_file_mb", 0)  # 0 would mean "unset" for a token override, but is a real setting
    big = make_pdf(pages=1) + b"\n%" + b"x" * 10
    with pytest.raises(up.UploadRefused, match="MB limit"):
        upload(conn, token, big)


def test_rejects_non_pdf_and_garbage(conn):
    token, _ = new_token(conn)
    with pytest.raises(up.UploadRefused, match="Only PDF"):
        upload(conn, token, b"hello world")
    with pytest.raises(up.UploadRefused, match="could not be read"):
        upload(conn, token, b"%PDF-1.4 not really a pdf")
    assert conn.execute("select count(*) from uploads").fetchone()[0] == 0


def test_too_many_chunks(conn):
    token, _ = new_token(conn)
    set_setting(conn, "max_chunks", 1)
    with pytest.raises(up.UploadRefused, match="too long"):
        upload(conn, token, make_pdf(pages=3))
    assert conn.execute("select count(*) from uploads").fetchone()[0] == 0  # slot refunded


def test_failed_embedding_refunds_slot(conn):
    token, _ = new_token(conn)

    def boom(texts):
        raise RuntimeError("model crashed")

    with pytest.raises(RuntimeError):
        upload(conn, token, embed=boom)
    assert conn.execute("select count(*) from uploads").fetchone()[0] == 0
    assert conn.execute("select count(*) from chunks").fetchone()[0] == 0
    assert upload(conn, token)  # can try again


def test_expired_upload_is_cleaned(conn):
    token, _ = new_token(conn)
    doc = upload(conn, token)
    conn.execute("update uploads set expires_at = now() - interval '1 minute' where id = %s", (doc.id,))
    assert up.cleanup_expired(conn) == 1
    assert up.get_active_upload(conn, token.id) is None
    assert conn.execute("select count(*) from chunks").fetchone()[0] == 0
    assert upload(conn, token)  # slot is free again (same-day quota permitting)


def test_expired_upload_is_hidden_even_before_cleanup_runs(conn):
    token, _ = new_token(conn)
    doc = upload(conn, token)
    conn.execute("update uploads set expires_at = now() - interval '1 minute' where id = %s", (doc.id,))
    assert up.get_active_upload(conn, token.id) is None


def test_demo_chunks_are_not_touched_by_cleanup(conn):
    conn.execute(
        "insert into chunks (source, page, content, embedding) values ('demo.pdf', 0, 'x', %s)",
        ([0.0] * EMBEDDING_DIM,),
    )
    up.cleanup_expired(conn)
    assert conn.execute("select count(*) from chunks where upload_id is null").fetchone()[0] == 1


def test_feedback_and_its_limit(conn):
    token, _ = new_token(conn)
    set_setting(conn, "feedback_per_day", 2)
    up.add_feedback(conn, token.id, "Great tool")
    up.add_feedback(conn, token.id, "Please support DOCX")
    with pytest.raises(up.UploadRefused, match="Daily feedback"):
        up.add_feedback(conn, token.id, "third")
    with pytest.raises(up.UploadRefused):
        up.add_feedback(conn, token.id, "   ")
    with pytest.raises(up.UploadRefused, match="2000"):
        up.add_feedback(conn, token.id, "x" * 2001)


def test_filename_is_sanitised(conn):
    assert up.sanitize_filename("../../etc/passwd") == "passwd"
    assert up.sanitize_filename("my paper (final)<1>.pdf") == "my paper _final__1_.pdf"
    assert len(up.sanitize_filename("a" * 500 + ".pdf")) == 100
