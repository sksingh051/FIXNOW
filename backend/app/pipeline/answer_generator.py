"""Context-only answer generator grounded strictly in retrieved manual chunks."""

from __future__ import annotations

from app.config import Settings
from app.llm.base import LLMClient, LLMGenerationError
from app.llm.mock_client import MockLLMClient
from app.llm.prompts import ANSWER_GENERATION_SYSTEM
from app.schemas.pipeline import Citation, LLMDiagnosisPayload, RepairStep, SymptomExtraction
from app.schemas.retrieval import RetrievedChunk


def _build_not_found_payload(chunks: list[RetrievedChunk]) -> LLMDiagnosisPayload:
    citations = [
        Citation(
            page=ch.page_no,
            section=ch.section_type,
            source_file=ch.source_file,
            manual_id=ch.manual_id,
        )
        for ch in chunks[:1]
    ]
    return LLMDiagnosisPayload(
        likely_causes=[],
        steps=[
            RepairStep(
                text=(
                    "Could not find a confident match for this symptom in your manual. "
                    "Please check the exact error code or upload the model-specific manual."
                ),
                safety="safe",
            )
        ],
        summary="Could not find this in your manual.",
        needs_technician=False,
        citations=citations,
    )


def _synthesize_grounded_mock_answer(
    chunks: list[RetrievedChunk],
    symptoms: SymptomExtraction,
    source_urls: dict[str, str | None],
) -> LLMDiagnosisPayload:
    """Create a grounded answer directly from top retrieved chunks for MockLLMClient."""
    top = chunks[0]
    lines = [ln.strip() for ln in top.text.splitlines() if ln.strip()]
    steps: list[RepairStep] = []
    causes: list[str] = []

    for line in lines:
        lower = line.lower()
        if "likely causes:" in lower or "cause:" in lower:
            causes.append(line.split(":", 1)[1].strip())
        elif line[0].isdigit() and "." in line[:4]:
            step_body = line.split(".", 1)[1].strip()
            for tag in ("[safe]", "[careful]", "[technician]"):
                step_body = step_body.replace(tag, "").strip()
            steps.append(RepairStep(text=step_body, safety=top.safety_level))
        elif "solution:" in lower or "remedy:" in lower:
            steps.append(RepairStep(text=line.split(":", 1)[1].strip(), safety=top.safety_level))

    if not steps:
        steps.append(
            RepairStep(
                text=f"Follow manual guidance on page {top.page_no}: {top.text[:220]}",
                safety=top.safety_level,
            )
        )

    citations = [
        Citation(
            page=ch.page_no,
            section=ch.section_type,
            source_file=ch.source_file,
            manual_id=ch.manual_id,
            source_url=source_urls.get(ch.manual_id),
        )
        for ch in chunks[:2]
    ]
    symptom_label = ", ".join(symptoms.symptoms) if symptoms.symptoms else symptoms.normalized_query
    return LLMDiagnosisPayload(
        likely_causes=causes or [f"Matched manual section: {top.heading or top.section_type}"],
        steps=steps,
        summary=f"Recommended checks for {symptom_label} based on {top.source_file}.",
        needs_technician=any(s.safety == "technician" for s in steps),
        citations=citations,
    )


def generate_grounded_answer(
    user_text: str,
    symptoms: SymptomExtraction,
    chunks: list[RetrievedChunk],
    llm_client: LLMClient,
    settings: Settings,
    source_urls: dict[str, str | None] | None = None,
) -> LLMDiagnosisPayload:
    """Generate structured repair steps using ONLY the retrieved chunks."""
    urls = source_urls or {}
    if not chunks:
        return _build_not_found_payload(chunks)

    top_score = max(chunk.rerank_score for chunk in chunks)
    if top_score < settings.rerank_score_threshold:
        return _build_not_found_payload(chunks)

    if isinstance(llm_client, MockLLMClient):
        return _synthesize_grounded_mock_answer(chunks, symptoms, urls)

    context_blocks = []
    for idx, ch in enumerate(chunks, start=1):
        context_blocks.append(
            f"[Excerpt {idx}] source={ch.source_file} | page={ch.page_no} | "
            f"section={ch.section_type} | safety={ch.safety_level}\n{ch.text}"
        )
    context_text = "\n\n---\n\n".join(context_blocks)

    user_prompt = (
        f"User question: {user_text}\n"
        f"Extracted symptoms: {symptoms.symptoms}\n"
        f"Error code: {symptoms.error_code}\n\n"
        f"Retrieved Manual Excerpts:\n{context_text}\n\n"
        "Respond using ONLY the excerpts above. Cite exact page numbers and source_file."
    )

    try:
        payload = llm_client.generate_json(
            system=ANSWER_GENERATION_SYSTEM,
            user=user_prompt,
            schema=LLMDiagnosisPayload,
        )
    except LLMGenerationError:
        return _synthesize_grounded_mock_answer(chunks, symptoms, urls)

    # Enrich citations with known manual_id and source_url if available
    page_to_chunk = {ch.page_no: ch for ch in chunks}
    if not payload.citations:
        payload.citations = [
            Citation(
                page=chunks[0].page_no,
                section=chunks[0].section_type,
                source_file=chunks[0].source_file,
                manual_id=chunks[0].manual_id,
                source_url=urls.get(chunks[0].manual_id),
            )
        ]
    else:
        seen_cits: set[tuple[int, str]] = set()
        deduped_cits: list[Citation] = []
        for cit in payload.citations:
            matched_chunk = page_to_chunk.get(cit.page, chunks[0])
            if cit.page not in page_to_chunk:
                cit.page = matched_chunk.page_no
            if not cit.source_file:
                cit.source_file = matched_chunk.source_file
            cit.manual_id = matched_chunk.manual_id
            cit.source_url = urls.get(matched_chunk.manual_id)
            key = (cit.page, cit.source_file)
            if key not in seen_cits:
                seen_cits.add(key)
                deduped_cits.append(cit)
        payload.citations = deduped_cits

    return payload
