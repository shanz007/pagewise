import streamlit as st

from app.search import list_sources, search

st.set_page_config(page_title="Pagewise", page_icon="📄", layout="centered")
st.title("📄 Pagewise")
st.caption("Search a PDF library by meaning, not keywords. Ask in English or Finnish.")


@st.cache_resource(show_spinner="Loading the language model (first visit only)...")
def warm_up():
    from app.embeddings import get_embeddings

    get_embeddings()
    return True


try:
    sources = list_sources()
except Exception as exc:  # connection or schema problem
    st.error("Could not reach the database. Check the DATABASE_URL secret.")
    st.caption(type(exc).__name__)
    st.stop()

if not sources:
    st.info("No documents are indexed yet. Run `python -m scripts.ingest data/` first.")
    st.stop()

with st.sidebar:
    st.header("Options")
    names = ["All documents"] + [s for s, _ in sources]
    choice = st.selectbox("Document", names)
    k = st.slider("Results", 1, 10, 5)
    st.markdown("**Indexed**")
    for name, n in sources:
        st.caption(f"{name} · {n} passages")
    st.caption("This is a public demo. Do not index private documents.")

query = st.text_input("Ask a question", placeholder="e.g. How was thermal comfort measured?")

if query:
    warm_up()
    with st.spinner("Searching..."):
        hits = search(query, k=k, source=None if choice == "All documents" else choice)
    if not hits:
        st.warning("No results.")
    for i, hit in enumerate(hits):
        with st.expander(
            f"{hit.source} · page {hit.page + 1} · match {hit.score:.2f}", expanded=(i == 0)
        ):
            st.write(hit.content)
