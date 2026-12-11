"""Reciprocal Rank Fusion (RRF) for combining BM25 and dense results."""

from __future__ import annotations

from app.schemas.retrieval import RetrievedChunk


def rrf_fuse(
    bm25_results: list[RetrievedChunk],
    dense_results: list[RetrievedChunk],
    k: int = 60,
    top_n: int = 20,
) -> list[RetrievedChunk]:
    """Fuse BM25 and dense ranked lists using Reciprocal Rank Fusion (k=60)."""
    fused: dict[str, RetrievedChunk] = {}

    for rank, chunk in enumerate(bm25_results, start=1):
        rrf_contrib = 1.0 / (k + rank)
        existing = fused.get(chunk.chunk_id)
        if existing is None:
            fused[chunk.chunk_id] = chunk.model_copy(update={"rrf_score": rrf_contrib})
        else:
            fused[chunk.chunk_id] = existing.model_copy(
                update={
                    "bm25_score": max(existing.bm25_score, chunk.bm25_score),
                    "rrf_score": existing.rrf_score + rrf_contrib,
                }
            )

    for rank, chunk in enumerate(dense_results, start=1):
        rrf_contrib = 1.0 / (k + rank)
        existing = fused.get(chunk.chunk_id)
        if existing is None:
            fused[chunk.chunk_id] = chunk.model_copy(update={"rrf_score": rrf_contrib})
        else:
            fused[chunk.chunk_id] = existing.model_copy(
                update={
                    "dense_score": max(existing.dense_score, chunk.dense_score),
                    "rrf_score": existing.rrf_score + rrf_contrib,
                }
            )

    ranked = sorted(fused.values(), key=lambda item: item.rrf_score, reverse=True)
    return [item.model_copy(update={"rrf_score": round(item.rrf_score, 6)}) for item in ranked[:top_n]]
