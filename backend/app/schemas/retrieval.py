"""Pydantic schemas for hybrid retrieval and evaluation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RetrievalMode = Literal["bm25_only", "dense_only", "hybrid", "hybrid_rerank"]


class RetrievedChunk(BaseModel):
    """Retrieved manual chunk with per-stage relevance scores."""

    chunk_id: str
    manual_id: str
    brand: str = ""
    model: str = ""
    series: str = ""
    device_type: str = ""
    section_type: str = ""
    page_no: int = 1
    safety_level: str = "safe"
    source_file: str = ""
    heading: str = ""
    text: str
    doc2query: list[str] = Field(default_factory=list)
    bm25_score: float = 0.0
    dense_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
