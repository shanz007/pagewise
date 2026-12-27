"""Embedding model, loaded once per process."""
from functools import lru_cache

import numpy as np

from app.config import EMBEDDING_DIM, EMBEDDING_MODEL


@lru_cache(maxsize=1)
def get_embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name=EMBEDDING_MODEL,
        encode_kwargs={"normalize_embeddings": True},
    )


def embed_query(text: str) -> np.ndarray:
    vector = np.asarray(get_embeddings().embed_query(text), dtype=np.float32)
    if vector.shape[0] != EMBEDDING_DIM:
        raise ValueError(
            f"Model returned {vector.shape[0]} dimensions, schema expects {EMBEDDING_DIM}."
        )
    return vector
