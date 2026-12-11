"""Doc2Query expansion for troubleshooting chunks."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.llm.base import LLMClient, LLMGenerationError
from app.llm.prompts import DOC2QUERY_SYSTEM
from app.schemas.common import SectionType
from app.schemas.ingestion import Doc2QueryOutput, ManualChunk

logger = logging.getLogger(__name__)


def generate_questions_for_chunk(
    chunk: ManualChunk,
    llm_client: LLMClient,
    max_questions: int = 5,
) -> list[str]:
    """Generate 3-5 user-style questions for a troubleshooting chunk."""
    user_prompt = (
        f"Appliance category: {chunk.device_type}\n"
        f"Brand/Model: {chunk.brand} {chunk.model}\n"
        f"Section heading: {chunk.heading or 'Troubleshooting'}\n\n"
        f"Manual excerpt:\n{chunk.text}"
    )
    try:
        output = llm_client.generate_json(
            system=DOC2QUERY_SYSTEM,
            user=user_prompt,
            schema=Doc2QueryOutput,
        )
        cleaned = [q.strip() for q in output.questions if q.strip()]
        return cleaned[:max_questions]
    except LLMGenerationError as exc:
        logger.warning("doc2query failed for chunk %s: %s", chunk.chunk_id, exc)
        return []


def enrich_troubleshooting_chunks(
    chunks: list[ManualChunk],
    llm_client: LLMClient | None,
    enabled: bool = True,
) -> list[ManualChunk]:
    """Populate `doc2query` concurrently on troubleshooting chunks when enabled."""
    if not enabled or llm_client is None:
        return chunks

    targets = [ch for ch in chunks if ch.section_type == SectionType.TROUBLESHOOTING]
    if not targets:
        return chunks

    def _populate(chunk: ManualChunk) -> None:
        chunk.doc2query = generate_questions_for_chunk(chunk, llm_client=llm_client)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_populate, targets))
    return chunks
