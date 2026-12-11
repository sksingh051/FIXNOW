"""Unified hybrid retrieval entrypoint supporting all evaluation stages."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.ingestion.indexer import TextEmbedder, get_embedder
from app.retrieval.bm25 import search_bm25
from app.retrieval.dense import search_dense
from app.retrieval.fusion import rrf_fuse
from app.retrieval.reranker import ChunkReranker, get_reranker, rerank_chunks
from app.schemas.retrieval import RetrievalMode, RetrievedChunk


def retrieve_chunks(
    bm25_query: str,
    dense_query: str,
    *,
    mode: RetrievalMode = "hybrid_rerank",
    manual_ids: list[str] | None = None,
    device_type: str | None = None,
    series: str | None = None,
    top_k: int = 5,
    candidate_k: int = 20,
    settings: Settings | None = None,
    embedder: TextEmbedder | None = None,
    reranker: ChunkReranker | None = None,
) -> list[RetrievedChunk]:
    """Run BM25, dense, RRF hybrid, or hybrid+rerank retrieval over filtered manuals."""
    cfg = settings or get_settings()

    if mode == "bm25_only":
        return search_bm25(
            query=bm25_query or dense_query,
            bm25_dir=cfg.bm25_dir,
            manual_ids=manual_ids,
            device_type=device_type,
            series=series,
            top_k=top_k,
        )

    active_embedder = embedder if embedder is not None else get_embedder(cfg.embedding_model)

    if mode == "dense_only":
        return search_dense(
            query=dense_query or bm25_query,
            qdrant_path=cfg.qdrant_path,
            embedder=active_embedder,
            manual_ids=manual_ids,
            device_type=device_type,
            series=series,
            top_k=top_k,
        )

    bm25_candidates = search_bm25(
        query=bm25_query or dense_query,
        bm25_dir=cfg.bm25_dir,
        manual_ids=manual_ids,
        device_type=device_type,
        series=series,
        top_k=candidate_k,
    )
    dense_candidates = search_dense(
        query=dense_query or bm25_query,
        qdrant_path=cfg.qdrant_path,
        embedder=active_embedder,
        manual_ids=manual_ids,
        device_type=device_type,
        series=series,
        top_k=candidate_k,
    )

    fused = rrf_fuse(
        bm25_candidates,
        dense_candidates,
        k=60,
        top_n=top_k if mode == "hybrid" else candidate_k,
    )

    if mode == "hybrid":
        return fused

    active_reranker = reranker if reranker is not None else get_reranker(cfg.reranker_model)
    return rerank_chunks(
        query=dense_query or bm25_query,
        chunks=fused,
        reranker=active_reranker,
        top_k=top_k,
    )
