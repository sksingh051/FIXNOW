"""Pydantic schemas for manual upload, confirmation, status, and library search."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import DeviceType


class DetectedManualMetadata(BaseModel):
    """Metadata auto-detected from the first pages of an uploaded PDF."""

    brand: str = ""
    model: str = ""
    series: str = ""
    device_type: DeviceType | None = None


class ManualUploadResponse(BaseModel):
    """Response returned by `POST /manuals/upload`."""

    manual_id: str
    status: str
    original_filename: str
    page_count: int
    detected_metadata: DetectedManualMetadata
    duplicate: bool = False
    message: str | None = None
    existing_model_manual_id: str | None = None
    device_type_mismatch_warning: str | None = None


class ManualConfirmRequest(BaseModel):
    """Confirmation payload starting background ingestion for an uploaded manual."""

    brand: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    series: str = ""
    device_type: DeviceType
    device_id: str | None = None


class ManualStatusResponse(BaseModel):
    """Polling status payload returned by `GET /manuals/{id}/status`."""

    manual_id: str
    status: str
    original_filename: str
    brand: str
    model: str
    series: str
    device_type: str
    page_count: int
    chunk_count: int
    ocr_used: bool
    error_message: str | None = None
    source: str
    source_url: str | None = None
    uploaded_at: datetime
    ingested_at: datetime | None = None
