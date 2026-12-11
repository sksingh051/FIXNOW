"""Dense vector retrieval via embedded Qdrant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

from app.ingestion.indexer import COLLECTION_NAME, TextEmbedder, get_qdrant_client
from app.schemas.retrieval import RetrievedChunk

TROUBLESHOOTING_BOOST = 1.08


def _build_qdrant_filter(
    manual_ids: list[str] | None = None,
    device_type: str | None = None,
    series: str | None = None,
) -> Filter | None:
    conditions: list[Any] = []
    if manual_ids:
        if len(manual_ids) == 1:
            conditions.append(
                FieldCondition(key="manual_id", match=MatchValue(value=manual_ids[0]))
            )
        else:
            conditions.append(FieldCondition(key="manual_id", match=MatchAny(any=manual_ids)))
    elif series:
        conditions.append(FieldCondition(key="series", match=MatchValue(value=series)))

    if device_type:
        conditions.append(FieldCondition(key="device_type", match=MatchValue(value=device_type)))

    return Filter(must=conditions) if conditions else None


def search_dense(
    query: str,
    qdrant_path: Path,
    embedder: TextEmbedder,
    manual_ids: list[str] | None = None,
    device_type: str | None = None,
    series: str | None = None,
    top_k: int = 20,
) -> list[RetrievedChunk]:
    """Search embedded Qdrant vectors filtered by manual_id or series + device_type."""
    if not query.strip() or not qdrant_path.exists():
        return []
    if manual_ids is not None and len(manual_ids) == 0:
        return []

    client = get_qdrant_client(qdrant_path)
    existing = {col.name for col in client.get_collections().collections}
    if COLLECTION_NAME not in existing:
        return []

    query_vector = embedder.embed_query(query)
    qdrant_filter = _build_qdrant_filter(
        manual_ids=manual_ids, device_type=device_type, series=series
    )

    response = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=qdrant_filter,
        limit=top_k,
        with_payload=True,
    )

    results: list[RetrievedChunk] = []
    for point in response.points:
        payload = point.payload or {}
        score = float(point.score)
        if payload.get("section_type") == "troubleshooting":
            score *= TROUBLESHOOTING_BOOST

        results.append(
            RetrievedChunk(
                chunk_id=str(payload.get("chunk_id", point.id)),
                manual_id=str(payload.get("manual_id", "")),
                brand=str(payload.get("brand", "")),
                model=str(payload.get("model", "")),
                series=str(payload.get("series", "")),
                device_type=str(payload.get("device_type", "")),
                section_type=str(payload.get("section_type", "")),
                page_no=int(payload.get("page_no", 1)),
                safety_level=str(payload.get("safety_level", "safe")),
                source_file=str(payload.get("source_file", "")),
                heading=str(payload.get("heading", "")),
                text=str(payload.get("text", "")),
                doc2query=list(payload.get("doc2query", [])),
                dense_score=round(score, 6),
            )
        )

    results.sort(key=lambda item: item.dense_score, reverse=True)
    return results[:top_k]
