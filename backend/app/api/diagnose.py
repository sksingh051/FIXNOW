"""Symptom-first diagnostic endpoint (`POST /diagnose`)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Conversation, Device, Diagnosis, Manual
from app.db.session import get_db
from app.llm.factory import create_llm_client
from app.pipeline.answer_generator import generate_grounded_answer
from app.pipeline.resolver import resolve_manual_for_device
from app.pipeline.safety import apply_safety_postprocessing
from app.pipeline.symptom_extractor import build_retrieval_queries, extract_symptoms
from app.retrieval.hybrid import retrieve_chunks
from app.schemas.pipeline import DiagnoseRequest, DiagnoseResponse

router = APIRouter(tags=["diagnose"])


def _is_under_warranty(device: Device) -> bool:
    if device.warranty_expiry is None:
        return False
    return device.warranty_expiry >= date.today()


@router.post("/diagnose", response_model=DiagnoseResponse)
def diagnose_device(
    payload: DiagnoseRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> DiagnoseResponse:
    """Run symptom extraction, manual resolution, hybrid retrieval, and safety-checked answer generation."""
    device = db.query(Device).filter(Device.id == payload.device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")

    owner_id = x_user_id or settings.demo_user_id

    convo: Conversation | None = None
    if payload.conversation_id:
        convo = (
            db.query(Conversation)
            .filter(
                Conversation.id == payload.conversation_id,
                Conversation.device_id == device.id,
            )
            .first()
        )
    if convo is None:
        convo = Conversation(device_id=device.id, clarification_rounds=0, messages=[])
        db.add(convo)
        db.commit()
        db.refresh(convo)

    messages = list(convo.messages or [])
    messages.append({"role": "user", "content": payload.message})
    combined_user_text = "\n".join(
        m["content"] for m in messages if m.get("role") == "user"
    ).strip()

    llm_client = create_llm_client(settings)

    symptoms = extract_symptoms(
        user_text=combined_user_text,
        device_type=device.device_type,
        llm_client=llm_client,
        clarification_rounds=convo.clarification_rounds,
        max_clarification_rounds=settings.max_clarification_rounds,
    )

    if symptoms.clarifying_question and convo.clarification_rounds < settings.max_clarification_rounds:
        convo.clarification_rounds += 1
        messages.append({"role": "assistant", "content": symptoms.clarifying_question})
        convo.messages = messages
        db.commit()
        return DiagnoseResponse(
            type="clarification",
            conversation_id=convo.id,
            question=symptoms.clarifying_question,
            symptoms=symptoms,
        )

    resolution = resolve_manual_for_device(
        device=device,
        db=db,
        settings=settings,
        owner_id=owner_id,
    )

    bm25_query, dense_query = build_retrieval_queries(symptoms, raw_user_text=combined_user_text)
    chunks = retrieve_chunks(
        bm25_query=bm25_query,
        dense_query=dense_query,
        mode="hybrid_rerank",
        manual_ids=resolution.manual_ids,
        device_type=device.device_type,
        top_k=5,
        settings=settings,
    )

    source_urls: dict[str, str | None] = {}
    if resolution.manual_ids:
        manuals = db.query(Manual).filter(Manual.id.in_(resolution.manual_ids)).all()
        source_urls = {m.id: m.source_url for m in manuals}

    raw_answer = generate_grounded_answer(
        user_text=combined_user_text,
        symptoms=symptoms,
        chunks=chunks,
        llm_client=llm_client,
        settings=settings,
        source_urls=source_urls,
    )
    final_answer = apply_safety_postprocessing(
        raw_answer=raw_answer,
        confidence_level=resolution.confidence_level,
        is_under_warranty=_is_under_warranty(device),
    )

    diagnosis = Diagnosis(
        device_id=device.id,
        conversation_id=convo.id,
        user_text=combined_user_text,
        extracted_symptoms=symptoms.model_dump(),
        confidence_level=resolution.confidence_level.value,
        answer=final_answer.model_dump(),
        retrieved_chunk_ids=[ch.chunk_id for ch in chunks],
        retrieval_scores=[
            {
                "chunk_id": ch.chunk_id,
                "page_no": ch.page_no,
                "bm25_score": ch.bm25_score,
                "dense_score": ch.dense_score,
                "rrf_score": ch.rrf_score,
                "rerank_score": ch.rerank_score,
            }
            for ch in chunks
        ],
    )
    db.add(diagnosis)
    messages.append({"role": "assistant", "content": final_answer.summary})
    convo.messages = messages
    convo.status = "completed"
    db.commit()
    db.refresh(diagnosis)

    return DiagnoseResponse(
        type="answer",
        conversation_id=convo.id,
        diagnosis_id=diagnosis.id,
        symptoms=symptoms,
        confidence_level=resolution.confidence_level,
        resolution_note=resolution.resolution_note,
        answer=final_answer,
        upload_prompt=resolution.upload_prompt,
        retrieved_chunks=chunks,
    )
