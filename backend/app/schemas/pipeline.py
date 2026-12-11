"""Pydantic schemas for the symptom-first diagnostic pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ConfidenceLevel, SafetyLevel
from app.schemas.retrieval import RetrievedChunk


class SymptomExtraction(BaseModel):
    """Structured symptoms extracted prior to manual retrieval."""

    device_type: str = "split_ac"
    symptoms: list[str] = Field(default_factory=list)
    error_code: str | None = None
    onset: str | None = None
    already_tried: list[str] = Field(default_factory=list)
    normalized_query: str = ""
    missing_info: list[str] = Field(default_factory=list)
    clarifying_question: str | None = None


class RepairStep(BaseModel):
    """A single imperative repair step with its safety classification."""

    text: str
    safety: SafetyLevel = SafetyLevel.SAFE


class Citation(BaseModel):
    """Manual page citation supporting an answer."""

    page: int
    section: str = ""
    source_file: str = ""
    manual_id: str | None = None
    source_url: str | None = None


class LLMDiagnosisPayload(BaseModel):
    """Raw structured answer returned by the LLM before safety post-processing."""

    likely_causes: list[str] = Field(default_factory=list)
    steps: list[RepairStep] = Field(default_factory=list)
    summary: str = ""
    needs_technician: bool = False
    citations: list[Citation] = Field(default_factory=list)


class DiagnosisAnswer(LLMDiagnosisPayload):
    """Final safety-enforced diagnostic answer returned to the user."""

    warranty_warning: str | None = None
    disclaimer: str = ""


class DiagnoseRequest(BaseModel):
    """Request body for `POST /diagnose`."""

    device_id: str
    message: str = Field(..., min_length=1)
    conversation_id: str | None = None


class DiagnoseResponse(BaseModel):
    """Response body for `POST /diagnose` (clarification or grounded answer)."""

    type: Literal["clarification", "answer"]
    conversation_id: str
    question: str | None = None
    diagnosis_id: str | None = None
    symptoms: SymptomExtraction | None = None
    confidence_level: ConfidenceLevel | None = None
    resolution_note: str | None = None
    answer: DiagnosisAnswer | None = None
    upload_prompt: bool = False
    retrieved_chunks: list[RetrievedChunk] = Field(default_factory=list)
