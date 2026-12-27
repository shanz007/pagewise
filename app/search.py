"""Semantic search over the chunks table."""
from dataclasses import dataclass

from app.db import connect
from app.embeddings import embed_query


@dataclass
class Hit:
    source: str
    page: int  # 0-based; show page + 1 to users
    content: str
    score: float  # cosine similarity, higher is better


def list_sources() -> list[tuple[str, int]]:
    with connect() as conn:
        rows = conn.execute(
            "select source, count(*) from chunks group by source order by source"
        ).fetchall()
    return [(r[0], r[1]) for r in rows]


def search(query: str, k: int = 5, source: str | None = None) -> list[Hit]:
    vector = embed_query(query)
    with connect() as conn:
        rows = conn.execute(
            """
            select source, page, content, 1 - (embedding <=> %(v)s) as score
            from chunks
            where (%(src)s::text is null or source = %(src)s)
            order by embedding <=> %(v)s
            limit %(k)s
            """,
            {"v": vector, "src": source, "k": k},
        ).fetchall()
    return [Hit(source=r[0], page=r[1], content=r[2], score=float(r[3])) for r in rows]
