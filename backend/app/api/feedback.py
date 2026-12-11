"""Feedback API endpoint (`POST /feedback`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import Diagnosis, Feedback
from app.db.session import get_db
from app.schemas.passport import FeedbackCreate, FeedbackRead

router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post("", response_model=FeedbackRead, status_code=201)
def submit_feedback(
    payload: FeedbackCreate,
    db: Annotated[Session, Depends(get_db)],
) -> FeedbackRead:
    """Record whether a diagnostic answer resolved the user's appliance issue."""
    diagnosis = db.query(Diagnosis).filter(Diagnosis.id == payload.diagnosis_id).first()
    if diagnosis is None:
        raise HTTPException(status_code=404, detail="Diagnosis not found.")

    entry = Feedback(
        diagnosis_id=payload.diagnosis_id,
        resolved=payload.resolved,
        comment=payload.comment,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return FeedbackRead(
        id=entry.id,
        diagnosis_id=entry.diagnosis_id,
        resolved=entry.resolved,
        comment=entry.comment,
        created_at=entry.created_at,
    )
