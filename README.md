# 📄 Pagewise

Search a PDF library **by meaning, not keywords**. Ask a question in English or Finnish and get the most relevant passages, with the file name and page number.

Built with LangChain text splitting, multilingual Hugging Face embeddings, Postgres + **pgvector** and a Streamlit front end.

## How it works

```
PDFs ──ingest.py──▶ chunks ──embeddings──▶ Postgres (pgvector) ◀── search ◀── Streamlit UI
                (1000 chars, 200 overlap)   (384-dim vectors)
```

## Quick start (local)

Requires Python 3.10+ and Docker.

```bash
git clone https://github.com/<you>/pagewise.git && cd pagewise
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env            # local database URL is already filled in
docker compose up -d            # local Postgres with pgvector
python -m scripts.init_db       # create table and indexes
cp /path/to/papers/*.pdf data/  # your PDFs
python -m scripts.ingest data/  # first run downloads the model (~470 MB)
streamlit run streamlit_app.py
```

## Configuration

| Setting | Where | Default |
|---|---|---|
| `DATABASE_URL` | `.env` or Streamlit secrets | none (required) |
| `EMBEDDING_MODEL` | environment | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| Chunk size / overlap | `app/config.py` | 1000 / 200 |

Changing the embedding model to one with a different vector size requires changing `vector(384)` in `sql/schema.sql` and `EMBEDDING_DIM` in `app/config.py`, then re-ingesting everything.

## Project layout

```
app/                 search code (db, embeddings, PDF chunking, queries)
scripts/             init_db, ingest, keepalive
sql/schema.sql       table, HNSW index, row-level security
streamlit_app.py     web UI
docker-compose.yml   local pgvector database
```

## Roadmap

- [ ] Answers with citations from a local or user-supplied LLM (optional)
- [ ] Per-user private collections
- [ ] Hybrid keyword + semantic ranking

## License
