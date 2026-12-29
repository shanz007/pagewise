# Pagewise container, works locally and on Google Cloud Run.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# requirements.txt already points pip at the CPU-only PyTorch index,
# so no separate torch install is needed (and no compiler: all wheels are prebuilt).
COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the multilingual model into the image: no download at start-up, faster cold starts.
RUN python -c "from sentence_transformers import SentenceTransformer; \
SentenceTransformer('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')"

COPY . .

# Run as a non-root user.
RUN useradd --create-home app && chown -R app /app
USER app

EXPOSE 8080
# Cloud Run sets $PORT. DATABASE_URL must come from the environment / Secret Manager, never the image.
CMD ["sh", "-c", "streamlit run streamlit_app.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true"]
