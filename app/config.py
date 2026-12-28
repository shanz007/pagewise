"""Settings shared by the app and the ingest script."""
import os

# Multilingual (Finnish/English and ~50 more languages), small enough for free hosting.
EMBEDDING_MODEL = os.environ.get(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
# Must match vector(N) in sql/schema.sql. Changing the model means a new schema and a re-ingest.
EMBEDDING_DIM = 384

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

# Shown in the app where visitors can request a token for the private-upload tab.
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "mail2shanaka@gmail.com")