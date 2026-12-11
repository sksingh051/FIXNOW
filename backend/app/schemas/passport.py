"""Pydantic schemas for Appliance Passport, reminders, catalog, and feedback."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DeviceType

WarrantyStatus = Literal["active", "expiring_soon", "expired", "unknown"]


class MaintenanceReminder(BaseModel):
    """Rule-based maintenance reminder for an appliance."""

    title: str
    interval_days: int
    next_due_date: date
    due_soon: bool = False


class DeviceCreate(BaseModel):
    """Request payload for creating an appliance passport."""

    nickname: str = Field(..., min_length=1, max_length=120)
    device_type: DeviceType
    brand: str = Field(..., min_length=1, max_length=100)
    model: str = Field(..., min_length=1, max_length=100)
    series: str = ""
    manual_id: str | None = None
    purchase_date: date | None = None
    warranty_months: int | None = Field(default=None, ge=0, le=240)
    notes: str | None = None


class DeviceUpdate(BaseModel):
    """Partial update payload for an appliance passport."""

    nickname: str | None = Field(default=None, min_length=1, max_length=120)
    device_type: DeviceType | None = None
    brand: str | None = None
    model: str | None = None
    series: str | None = None
    manual_id: str | None = None
    purchase_date: date | None = None
    warranty_months: int | None = Field(default=None, ge=0, le=240)
    notes: str | None = None


class DeviceRead(BaseModel):
    """Serialized appliance passport including warranty and manual summary."""

    id: str
    nickname: str
    device_type: str
    brand: str
    model: str
    series: str
    manual_id: str | None = None
    manual_status: str | None = None
    manual_filename: str | None = None
    manual_page_count: int | None = None
    manual_ocr_used: bool = False
    manual_error_message: str | None = None
    purchase_date: date | None = None
    warranty_months: int | None = None
    warranty_expiry: date | None = None
    warranty_status: WarrantyStatus = "unknown"
    notes: str | None = None
    created_at: datetime
    maintenance_reminders: list[MaintenanceReminder] = Field(default_factory=list)


class AttachManualRequest(BaseModel):
    """Request body for `POST /devices/{id}/attach-manual`."""

    manual_id: str | None = None


class DeviceHistoryItem(BaseModel):
    """Diagnostic history record with optional user feedback outcome."""

    diagnosis_id: str
    user_text: str
    confidence_level: str
    extracted_symptoms: dict[str, Any] = Field(default_factory=dict)
    answer: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    resolved: bool | None = None
    comment: str | None = None


class FeedbackCreate(BaseModel):
    """Request payload for `POST /feedback`."""

    diagnosis_id: str
    resolved: bool
    comment: str | None = None


class FeedbackRead(BaseModel):
    """Response payload for `POST /feedback`."""

    id: str
    diagnosis_id: str
    resolved: bool
    comment: str | None = None
    created_at: datetime


class CatalogModelItem(BaseModel):
    """Model entry exposed in the catalog dropdown."""

    manual_id: str
    brand: str
    model: str
    series: str
    device_type: str
    source: str
    page_count: int
