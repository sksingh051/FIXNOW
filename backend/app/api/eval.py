"""Evaluation metrics and feedback summary endpoint."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Diagnosis, Feedback
from app.db.session import get_db

router = APIRouter(prefix="/eval", tags=["eval"])


@router.get("/results")
def get_eval_results(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Return saved retrieval eval metrics alongside live feedback fix success rate."""
    results_path = settings.data_dir / "eval" / "results.json"
    eval_data: dict[str, Any] = {
        "generated_at": None,
        "total_queries": 0,
        "modes": {},
    }
    if results_path.exists():
        eval_data = json.loads(results_path.read_text(encoding="utf-8"))

    total_feedback = db.query(Feedback).count()
    resolved_count = db.query(Feedback).filter(Feedback.resolved.is_(True)).count()
    total_diagnoses = db.query(Diagnosis).count()

    fix_success_rate = round(resolved_count / total_feedback, 4) if total_feedback > 0 else None

    return {
        "eval": eval_data,
        "feedback_stats": {
            "total_diagnoses": total_diagnoses,
            "total_feedback": total_feedback,
            "resolved_count": resolved_count,
            "fix_success_rate": fix_success_rate,
        },
    }
