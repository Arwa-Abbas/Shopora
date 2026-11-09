"""Bounded lexical, semantic and reciprocal-rank-fusion retrieval."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.orm import Session

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_VERSION = "all-MiniLM-L6-v2-1110a243"
VECTOR_DIMENSIONS = 384


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device="cpu")
    if model.get_sentence_embedding_dimension() != VECTOR_DIMENSIONS:
        raise ValueError("Embedding model dimension does not match the database")
    return model


def embed_query(query: str) -> list[float]:
    return _model().encode(query, normalize_embeddings=True).tolist()


@dataclass(frozen=True)
class RankedProduct:
    parent_asin: str
    score: float


def vector_literal(values: list[float]) -> str:
    if len(values) != VECTOR_DIMENSIONS or any(not (-1.0 <= value <= 1.0) for value in values):
        raise ValueError("Expected a normalized 384-dimensional vector")
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def lexical_candidates(db: Session, query: str, limit: int) -> list[str]:
    rows = db.execute(
        text("""SELECT parent_asin FROM products
                WHERE search_document @@ websearch_to_tsquery('english', :query)
                ORDER BY ts_rank_cd(search_document, websearch_to_tsquery('english', :query)) DESC,
                         parent_asin ASC LIMIT :limit"""),
        {"query": query, "limit": limit},
    )
    return [row[0] for row in rows]


def vector_candidates(db: Session, vector: list[float], limit: int) -> list[str]:
    rows = db.execute(
        text("""SELECT parent_asin FROM product_embeddings
                WHERE model_version = :version
                ORDER BY embedding <=> CAST(:vector AS vector), parent_asin ASC LIMIT :limit"""),
        {"version": MODEL_VERSION, "vector": vector_literal(vector), "limit": limit},
    )
    return [row[0] for row in rows]


def reciprocal_rank_fusion(
    lexical: list[str], semantic: list[str], limit: int, k: int = 60
) -> list[RankedProduct]:
    scores: dict[str, float] = {}
    for candidates in (lexical, semantic):
        for rank, asin in enumerate(candidates, start=1):
            scores[asin] = scores.get(asin, 0.0) + 1 / (k + rank)
    return [
        RankedProduct(asin, score)
        for asin, score in sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
    ]


def retrieve(
    db: Session,
    query: str,
    mode: str,
    limit: int,
    embed_query: Callable[[str], list[float]] | None = None,
) -> list[RankedProduct]:
    candidate_limit = min(max(limit * 4, 40), 200)
    lexical = lexical_candidates(db, query, candidate_limit) if mode != "vector" else []
    semantic = (
        vector_candidates(db, embed_query(query), candidate_limit)
        if mode != "lexical" and embed_query is not None
        else []
    )
    if mode == "vector":
        return [RankedProduct(asin, 1 / rank) for rank, asin in enumerate(semantic, 1)][:limit]
    if mode == "lexical":
        return [RankedProduct(asin, 1 / rank) for rank, asin in enumerate(lexical, 1)][:limit]
    return reciprocal_rank_fusion(lexical, semantic, limit)
