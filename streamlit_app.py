import re
import time
from datetime import timezone
from pathlib import Path

import streamlit as st

from app import uploads as up
from app.db import connect
from app.search import list_sources, search

REPO_URL = "https://github.com/shanz007/pagewise"
CONTACT_EMAIL = "mail2shanaka@gmail.com"

st.set_page_config(page_title="Pagewise", page_icon="📄", layout="centered")
# Our own static stylesheet (frame, shaded tabs, highlighted search box). No user input in it.
st.markdown(
    f"<style>{(Path(__file__).parent / 'app' / 'style.css').read_text()}</style>",
    unsafe_allow_html=True,
)
st.title("📄 Pagewise")
st.markdown("**Find instant answers across English and Finnish PDFs—with exact page numbers.**")
st.caption("Ask a question in English or Finnish and jump straight to the matching passage, with zero AI guesswork.")


@st.cache_resource(show_spinner="Getting ready for your first search (this takes a moment)...")
def warm_up():
    from app.embeddings import get_embeddings

    get_embeddings()
    return True


@st.cache_data(ttl=60, show_spinner=False)
def public_settings() -> dict:
    try:
        with connect(register=False) as conn:
            return up.load_settings(conn)
    except Exception:
        return dict(up.DEFAULTS)


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$])")


def plain(text: str) -> str:
    """Show document text literally: no links, images, HTML or formatting from the PDF."""
    return _MD_SPECIAL.sub(r"\\\1", text)


def clean_query(text: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", text or "").strip()[:500]


def show_hits(hits):
    if not hits:
        st.warning("😕 Nothing matched. Try asking in different words.")
        return
    for i, hit in enumerate(hits):
        with st.expander(
            f"{hit.source} · page {hit.page + 1} · Relevance {hit.score:.2f}", expanded=(i == 0)
        ):
            st.markdown(plain(hit.content))
    st.caption("💡 Relevance score (0–1): Measures meaning similarity across languages, not exact keyword matches. Anything above 0.25 is usually a strong hit.")


def show_db_error(exc: Exception):
    st.error("😔 We can't reach the document library right now. Please try again in a moment.")
    with st.expander("Technical details"):
        st.caption(f"{type(exc).__name__}: {str(exc)[:200]}")


# ---------------------------------------------------------------- examples tab
def render_demo():
    st.markdown("Test cross-language search right now on sample Finnish & English PDFs—no sign-up needed.")
    try:
        sources = list_sources()
    except Exception as exc:
        show_db_error(exc)
        return
    if not sources:
        st.info("📭 There are no example documents yet. Please check back soon.")
        return

    col1, col2 = st.columns([3, 1])
    choice = col1.selectbox("Choose a sample document ", ["All example documents"] + [s for s, _ in sources])
    k = col2.slider("Max passages to show   ", 1, 10, 5, key="demo_k")
    query = st.text_input(
        " Ask a question (in English or Finnish)?",
        placeholder="e.g. How was thermal comfort measured?",
        key="demo_q",
        max_chars=500,
    )
    query = clean_query(query)
    if query:
        warm_up()
        with st.spinner("🔎 Searching..."):
            show_hits(
                search(query, k=k, source=None if choice == "All example documents" else choice)
            )
    else:
        st.caption("💡 Tip: ask a full question, like you would ask a person.")
    with st.expander(" Example documents"):
        for name, n in sources:
            st.caption(f"{name} · {n} passages")


# ---------------------------------------------------------------- own document tab
def good_to_know(s: dict):
    with st.container(border=True):
        st.markdown(
            f"""**ℹ️ Demo Specs & Privacy**
- Please **don't upload anything private or sensitive (confidential)**. This is a public demo application.
- **File limits:** Upload **1 digital PDF at a time** (up to {s['max_file_mb']} MB / {s['max_pages']} pages). Scanned images without selectable text aren't supported yet.
- **Fair use:** Free demo capacity is **{s['daily_upload_limit_per_user']} uploads per person per day** ({s['daily_upload_limit_global']} in total across all users).
- **Privacy & auto-delete:** Text is stored temporarily on Streamlit & Supabase and **automatically deleted after {s['retention_days']}** days (or instantly when you click Delete).
- This is an early demo. Results may not be perfect, and the service may change or pause."""
        )


def _start_processing():
    # Runs before the page re-renders, so every control is already disabled while we work.
    st.session_state["processing"] = True


def _note_failed_login():
    fails = st.session_state.get("login_fails", 0) + 1
    if fails >= 5:  # brief pause after repeated wrong codes
        st.session_state["lock_until"] = time.time() + 60
        fails = 0
    st.session_state["login_fails"] = fails


def render_own():
    s = public_settings()
    st.markdown("Want to try Pagewise on **your own PDF**?  It simply takes only three steps:")
    st.markdown("**1.** Request a free access code   **2.** Upload your PDF    **3.** Ask questions")
    good_to_know(s)

    state_token = st.session_state.get("token")
    if state_token is not None:
        try:
            with connect(register=False) as conn:
                valid = up.token_is_valid(conn, state_token.id)
        except Exception as exc:
            show_db_error(exc)
            return
        if not valid:
            st.session_state.pop("token", None)
            state_token = None

    if state_token is None:
        st.markdown("#### Enter your access code")
        with st.form("login"):
            raw = st.text_input("Access code", type="password", max_chars=80)
            submitted = st.form_submit_button("Unlock Upload")
            mail = f"mailto:{CONTACT_EMAIL}?subject=Pagewise%20access%20code%20request"
            st.info(
                f"✉️ **Need an access code?** [Request a free code via email]({mail}) "
                "— just share a quick note on what kind of PDFs you want to test, and I'll send one over!"
            )
        if submitted:
            if st.session_state.get("lock_until", 0) > time.time():
                st.error("Too many attempts. Please wait a minute and try again.")
            else:
                code = (raw or "").strip()
                if not up.looks_like_token(code):
                    _note_failed_login()
                    st.error(
                        "That doesn't look like an access code. It starts with pw_ and contains "
                        "only letters, numbers, - and _."
                    )
                else:
                    try:
                        with connect(register=False) as conn:
                            found = up.verify_token(conn, code)
                    except Exception as exc:
                        show_db_error(exc)
                        return
                    if found:
                        st.session_state["login_fails"] = 0
                        st.session_state["token"] = found
                        st.rerun()
                    _note_failed_login()
                    st.error("That access code isn't valid, has expired or was revoked.")
        # Uploading is impossible without a code: show the uploader, locked.
        st.markdown("#### 📤 Upload your PDF")
        st.file_uploader(
            "Enter a valid access code above to unlock uploads",
            type=["pdf"],
            disabled=True,
            key="locked_uploader",
        )
        return

    token = state_token
    busy = st.session_state.get("processing", False)
    head, out = st.columns([4, 1])
    head.success(f"👋 Hi {token.label}!")
    if out.button("Sign out", disabled=busy):
        st.session_state.pop("token", None)
        st.rerun()

    try:
        with connect() as conn:
            active = up.get_active_upload(conn, token.id)
            used_all, used_user = up.daily_usage(conn, token.id)
            settings = up.load_settings(conn)
    except Exception as exc:
        show_db_error(exc)
        st.session_state["processing"] = False
        return
    max_mb, max_pages = up.limits_for(settings, token)
    left_all = max(settings["daily_upload_limit_global"] - used_all, 0)
    left_user = max(settings["daily_upload_limit_per_user"] - used_user, 0)

    if active is None:
        st.markdown("#### 📤 Upload your PDF")
        st.caption(
            f"Up to {max_mb} MB and {max_pages} pages · Uploads left today: "
            f"{left_user} for you, {left_all} for everyone (resets at midnight UTC)"
        )
        problem = st.session_state.pop("upload_error", None)
        if problem:
            st.error(problem)
        key = f"uploader_{st.session_state.get('uploader_n', 0)}"
        file = st.file_uploader("Choose a PDF file", type=["pdf"], key=key, disabled=busy)
        agree = st.checkbox(
            "I understand this is a public demo and my PDF contains nothing private or sensitive.",
            disabled=busy,
        )
        st.button(
            "⏳ Processing, please wait..." if busy else "📤 Upload",
            key="upload_btn",
            disabled=busy or not (file and agree),
            on_click=_start_processing,
        )
        if busy:
            if not (file and agree):  # e.g. the page was refreshed mid-way
                st.session_state["processing"] = False
                st.rerun()
            bar = st.progress(0.0, text="Reading your PDF...")
            outcome = None
            try:
                with connect() as conn:
                    up.process_upload(
                        conn,
                        token,
                        file.getvalue(),
                        file.name,
                        progress=lambda d, t: bar.progress(
                            d / t, text=f"Getting your document ready... {int(d / t * 100)}%"
                        ),
                    )
                outcome = "ok"
            except up.UploadRefused as exc:
                st.session_state["upload_error"] = str(exc)
            except Exception:
                st.session_state["upload_error"] = (
                    "😔 Something went wrong while reading your file. Please try a different PDF."
                )
            finally:
                st.session_state["processing"] = False  # always re-enable the controls
            if outcome == "ok":
                st.session_state["uploader_n"] = st.session_state.get("uploader_n", 0) + 1
            st.rerun()
    else:
        st.session_state["processing"] = False
        expires = active.expires_at.astimezone(timezone.utc).strftime("%Y-%m-%d")
        st.markdown(f"#### 📄 Your document: {active.filename}")
        st.caption(
            f"{active.pages} pages · Auto-deletes on {expires} "
            "(or remove it now to upload another PDF)."
        )
        if st.button("🗑️ Delete my document"):
            with connect() as conn:
                up.delete_upload(conn, token.id, active.id)
            st.rerun()

        st.markdown("#### 🔎 Ask about your document")
        k = st.slider(" Max passages to show", 1, 10, 5, key="own_k")
        query = st.text_input(
            "Ask a question (in English or Finnish) ?",
            placeholder="e.g. How was thermal comfort measured?",
            key="own_q",
            max_chars=500,
        )
        query = clean_query(query)
        if query:
            warm_up()
            with st.spinner("🔎 Searching..."):
                show_hits(search(query, k=k, upload_id=active.id))

    with st.expander("💬 Share feedback or suggest a real-world use case"):
        st.caption("Did Pagewise find the right page? Tell me what worked, what missed, or what kind of documents you'd love to search next!")
        with st.form("feedback", clear_on_submit=True):
            msg = st.text_area("Your feedback or use-case idea", max_chars=2000, disabled=busy)
            sent = st.form_submit_button("Send", disabled=busy)
        if sent:
            try:
                with connect() as conn:
                    up.add_feedback(conn, token.id, msg)
                st.success("Thank you! Your comment was saved.")
            except up.UploadRefused as exc:
                st.warning(str(exc))


tab_demo, tab_own = st.tabs(["Explore examples", "Test Pagewise on your own PDF"])
with tab_demo:
    render_demo()
with tab_own:
    render_own()

st.divider()
st.caption(f"Pagewise is open source (MIT licence) · [Code on GitHub]({REPO_URL})")
st.caption("Built by Shanaka with ❤️ using [Streamlit](https://streamlit.io)")
