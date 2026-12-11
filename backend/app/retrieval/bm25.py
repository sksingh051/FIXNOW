"""BM25 sparse retrieval over per-manual pickled indexes."""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

from app.ingestion.indexer import tokenize_for_bm25
from app.schemas.retrieval import RetrievedChunk

TROUBLESHOOTING_BOOST = 1.15


def _load_bm25_file(pkl_path: Path) -> dict[str, Any] | None:
    if not pkl_path.exists():
        return None
    with pkl_path.open("rb") as f:
        return pickle.load(f)


def search_bm25(
    query: str,
    bm25_dir: Path,
    manual_ids: list[str] | None = None,
    device_type: str | None = None,
    series: str | None = None,
    top_k: int = 20,
) -> list[RetrievedChunk]:
    """Search BM25 indexes filtered by manual_ids or (series, device_type)."""
    tokens = tokenize_for_bm25(query)
    if not tokens or not bm25_dir.exists():
        return []

    if manual_ids is not None:
        candidate_files = [bm25_dir / f"{mid}.pkl" for mid in manual_ids]
    else:
        candidate_files = sorted(bm25_dir.glob("*.pkl"))

    scored_results: list[RetrievedChunk] = []
    series_lower = (series or "").strip().lower()

    for pkl_path in candidate_files:
        payload = _load_bm25_file(pkl_path)
        if not payload or payload.get("bm25") is None:
            continue

        bm25 = payload["bm25"]
        records: list[dict[str, Any]] = payload.get("records", [])
        if not records:
            continue

        raw_scores = bm25.get_scores(tokens)
        for record, raw_score in zip(records, raw_scores, strict=True):
            if device_type and record.get("device_type") != device_type:
                continue
            if (
                manual_ids is None
                and series_lower
                and record.get("series", "").strip().lower() != series_lower
            ):
                continue

            score = float(raw_score)
            if score <= 0.0:
                continue
            if record.get("section_type") == "troubleshooting":
                score *= TROUBLESHOOTING_BOOST

            scored_results.append(
                RetrievedChunk(
                    chunk_id=record["chunk_id"],
                    manual_id=record["manual_id"],
                    brand=record.get("brand", ""),
                    model=record.get("model", ""),
                    series=record.get("series", ""),
                    device_type=record.get("device_type", ""),
                    section_type=record.get("section_type", ""),
                    page_no=int(record.get("page_no", 1)),
                    safety_level=record.get("safety_level", "safe"),
                    source_file=record.get("source_file", ""),
                    heading=record.get("heading", ""),
                    text=record["text"],
                    doc2query=record.get("doc2query", []),
                    bm25_score=round(score, 6),
                )
            )

    scored_results.sort(key=lambda item: item.bm25_score, reverse=True)
    return scored_results[:top_k]
