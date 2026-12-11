"""Cross-encoder reranker (`BAAI/bge-reranker-base`)."""

from __future__ import annotations

import math
from typing import Protocol

from app.schemas.retrieval import RetrievedChunk

_RERANKERS: dict[str, CrossEncoderReranker] = {}


class ChunkReranker(Protocol):
    """Protocol for pairwise query-chunk rerankers."""

    def score_pairs(self, query: str, texts: list[str]) -> list[float]:
        """Return normalized relevance scores in [0, 1] for each (query, text) pair."""
        ...


def _sigmoid(logit: float) -> float:
    clamped = max(-30.0, min(30.0, float(logit)))
    return 1.0 / (1.0 + math.exp(-clamped))


class CrossEncoderReranker:
    """Lazy-loaded sentence-transformers CrossEncoder reranker."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        from sentence_transformers import CrossEncoder

        self.model_name = model_name
        self._model = CrossEncoder(model_name)

    def score_pairs(self, query: str, texts: list[str]) -> list[float]:
        """Score (query, chunk_text) pairs and map logits via sigmoid to [0, 1]."""
        if not texts:
            return []
        pairs = [(query, text) for text in texts]
        raw_scores = self._model.predict(pairs, show_progress_bar=False)
        return [_sigmoid(float(score)) for score in raw_scores]


def get_reranker(model_name: str = "BAAI/bge-reranker-base") -> CrossEncoderReranker:
    """Return cached CrossEncoderReranker instance."""
    if model_name not in _RERANKERS:
        _RERANKERS[model_name] = CrossEncoderReranker(model_name=model_name)
    return _RERANKERS[model_name]


def rerank_chunks(
    query: str,
    chunks: list[RetrievedChunk],
    reranker: ChunkReranker,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Rerank candidate chunks using a CrossEncoder and keep top_k."""
    if not chunks:
        return []

    scores = reranker.score_pairs(query, [chunk.text for chunk in chunks])
    reranked: list[RetrievedChunk] = []
    for chunk, score in zip(chunks, scores, strict=True):
        adjusted = float(score)
        if chunk.section_type == "troubleshooting":
            adjusted = min(1.0, adjusted * 1.04)
        reranked.append(chunk.model_copy(update={"rerank_score": round(adjusted, 6)}))

    reranked.sort(key=lambda item: item.rerank_score, reverse=True)
    return reranked[:top_k]
