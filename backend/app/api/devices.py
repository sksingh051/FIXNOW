"""Appliance Passport CRUD, warranty/reminder logic, history, and manual attachment."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Device, Diagnosis, Manual
from app.db.session import get_db
from app.schemas.common import ManualSource, ManualStatus
from app.schemas.passport import (
    AttachManualRequest,
    DeviceCreate,
    DeviceHistoryItem,
    DeviceRead,
    DeviceUpdate,
    MaintenanceReminder,
    WarrantyStatus,
)

router = APIRouter(prefix="/devices", tags=["devices"])

MAINTENANCE_RULES: dict[str, list[tuple[str, int]]] = {
    "split_ac": [
        ("Clean indoor dust / air filter", 30),
        ("Inspect outdoor unit clearance & drain line", 90),
    ],
    "washing_machine": [
        ("Run empty hot Drum Clean cycle", 30),
        ("Clean drain pump filter (coin trap)", 60),
    ],
}


def compute_warranty_expiry(purchase_date: date | None, warranty_months: int | None) -> date | None:
    """Compute calendar-month warranty expiry date from purchase_date + warranty_months."""
    if purchase_date is None or warranty_months is None:
        return None
    total_months = (purchase_date.month - 1) + warranty_months
    target_year = purchase_date.year + total_months // 12
    target_month = (total_months % 12) + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(purchase_date.day, max_day))


def compute_warranty_status(warranty_expiry: date | None) -> WarrantyStatus:
    """Return active / expiring_soon (<30d) / expired / unknown warranty status."""
    if warranty_expiry is None:
        return "unknown"
    days_left = (warranty_expiry - date.today()).days
    if days_left < 0:
        return "expired"
    if days_left < 30:
        return "expiring_soon"
    return "active"


def compute_maintenance_reminders(device: Device) -> list[MaintenanceReminder]:
    """Generate rule-based maintenance reminders with next-due dates."""
    anchor = device.purchase_date or device.created_at.date()
    today = date.today()
    reminders: list[MaintenanceReminder] = []

    for title, interval_days in MAINTENANCE_RULES.get(device.device_type, []):
        elapsed = max(0, (today - anchor).days)
        cycles = elapsed // interval_days + 1
        next_due = anchor + timedelta(days=cycles * interval_days)
        due_soon = (next_due - today).days <= 7
        reminders.append(
            MaintenanceReminder(
                title=title,
                interval_days=interval_days,
                next_due_date=next_due,
                due_soon=due_soon,
            )
        )
    return reminders


def _serialize_device(device: Device) -> DeviceRead:
    manual = device.manual
    return DeviceRead(
        id=device.id,
        nickname=device.nickname,
        device_type=device.device_type,
        brand=device.brand,
        model=device.model,
        series=device.series,
        manual_id=device.manual_id,
        manual_status=manual.status if manual else None,
        manual_filename=manual.original_filename if manual else None,
        manual_page_count=manual.page_count if manual else None,
        manual_ocr_used=bool(manual.ocr_used) if manual else False,
        manual_error_message=manual.error_message if manual else None,
        purchase_date=device.purchase_date,
        warranty_months=device.warranty_months,
        warranty_expiry=device.warranty_expiry,
        warranty_status=compute_warranty_status(device.warranty_expiry),
        notes=device.notes,
        created_at=device.created_at,
        maintenance_reminders=compute_maintenance_reminders(device),
    )


def _find_matching_manual(
    db: Session,
    brand: str,
    model: str,
    settings: Settings,
    owner_id: str,
) -> Manual | None:
    if not brand.strip() or not model.strip():
        return None
    query = db.query(Manual).filter(
        Manual.status == ManualStatus.READY.value,
        Manual.source != ManualSource.GENERIC_KB.value,
        func.lower(Manual.brand) == brand.strip().lower(),
        func.lower(Manual.model) == model.strip().lower(),
    )
    if settings.library_mode == "private":
        query = query.filter(
            (Manual.source == ManualSource.SEED.value) | (Manual.owner_id == owner_id)
        )
    return query.first()


@router.get("", response_model=list[DeviceRead])
def list_devices(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> list[DeviceRead]:
    """List all appliance passport entries for the active demo user."""
    owner_id = x_user_id or settings.demo_user_id
    devices = (
        db.query(Device)
        .filter(Device.owner_id == owner_id)
        .order_by(Device.created_at.desc())
        .all()
    )
    return [_serialize_device(d) for d in devices]


@router.post("", response_model=DeviceRead, status_code=201)
def create_device(
    payload: DeviceCreate,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> DeviceRead:
    """Create a new appliance passport and auto-attach a matching library manual if available."""
    owner_id = x_user_id or settings.demo_user_id
    manual_id = payload.manual_id
    if manual_id:
        manual = db.query(Manual).filter(Manual.id == manual_id).first()
        if manual is None:
            raise HTTPException(status_code=404, detail="Specified manual_id not found.")
    else:
        matched = _find_matching_manual(db, payload.brand, payload.model, settings, owner_id)
        if matched is not None:
            manual_id = matched.id

    expiry = compute_warranty_expiry(payload.purchase_date, payload.warranty_months)
    device = Device(
        owner_id=owner_id,
        nickname=payload.nickname,
        device_type=payload.device_type.value,
        brand=payload.brand.strip(),
        model=payload.model.strip(),
        series=payload.series.strip(),
        manual_id=manual_id,
        purchase_date=payload.purchase_date,
        warranty_months=payload.warranty_months,
        warranty_expiry=expiry,
        notes=payload.notes,
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


@router.get("/{device_id}", response_model=DeviceRead)
def get_device(
    device_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> DeviceRead:
    """Fetch a single appliance passport by ID."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")
    return _serialize_device(device)


@router.put("/{device_id}", response_model=DeviceRead)
def update_device(
    device_id: str,
    payload: DeviceUpdate,
    db: Annotated[Session, Depends(get_db)],
) -> DeviceRead:
    """Update appliance passport fields and recompute warranty expiry."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")

    update_data = payload.model_dump(exclude_unset=True)
    if "device_type" in update_data and update_data["device_type"] is not None:
        update_data["device_type"] = update_data["device_type"].value

    for field, value in update_data.items():
        setattr(device, field, value)

    device.warranty_expiry = compute_warranty_expiry(device.purchase_date, device.warranty_months)
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


@router.delete("/{device_id}", status_code=204)
def delete_device(
    device_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete an appliance passport and its associated history."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")
    db.delete(device)
    db.commit()
    return Response(status_code=204)


@router.get("/{device_id}/history", response_model=list[DeviceHistoryItem])
def get_device_history(
    device_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> list[DeviceHistoryItem]:
    """Return past diagnoses and feedback outcomes for a device."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")

    diagnoses = (
        db.query(Diagnosis)
        .filter(Diagnosis.device_id == device_id)
        .order_by(Diagnosis.created_at.desc())
        .all()
    )
    items: list[DeviceHistoryItem] = []
    for diag in diagnoses:
        latest_feedback = diag.feedback_entries[-1] if diag.feedback_entries else None
        items.append(
            DeviceHistoryItem(
                diagnosis_id=diag.id,
                user_text=diag.user_text,
                confidence_level=diag.confidence_level,
                extracted_symptoms=diag.extracted_symptoms,
                answer=diag.answer,
                created_at=diag.created_at,
                resolved=latest_feedback.resolved if latest_feedback else None,
                comment=latest_feedback.comment if latest_feedback else None,
            )
        )
    return items


@router.post("/{device_id}/attach-manual", response_model=DeviceRead)
def attach_manual_to_device(
    device_id: str,
    payload: AttachManualRequest,
    db: Annotated[Session, Depends(get_db)],
) -> DeviceRead:
    """Attach or detach (manual_id=null) a manual on a device."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found.")

    if payload.manual_id is not None:
        manual = db.query(Manual).filter(Manual.id == payload.manual_id).first()
        if manual is None:
            raise HTTPException(status_code=404, detail="Manual not found.")
        device.manual_id = manual.id
    else:
        device.manual_id = None

    db.commit()
    db.refresh(device)
    return _serialize_device(device)
