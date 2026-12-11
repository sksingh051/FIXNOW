"""Manual resolution fallback chain: exact attached -> brand+model -> series -> generic KB."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Device, Manual
from app.ingestion.indexer import TextEmbedder
from app.schemas.common import ConfidenceLevel, ManualSource, ManualStatus
from scripts.seed_generic_kb import seed_generic_kb


@dataclass
class ResolutionResult:
    """Resolved manual scope, confidence tier, and whether to prompt for upload."""

    manual_ids: list[str]
    confidence_level: ConfidenceLevel
    upload_prompt: bool
    resolution_note: str
    resolved_manual: Manual | None = None


def fetch_official_manual(model: str) -> str | None:
    """Stub hook for future automatic official manual lookup/download (not implemented)."""
    _ = model
    return None


def _visibility_filter(settings: Settings, owner_id: str):
    if settings.library_mode == "private":
        return or_(
            Manual.source.in_([ManualSource.SEED.value, ManualSource.GENERIC_KB.value]),
            Manual.owner_id == owner_id,
        )
    return True


def resolve_manual_for_device(
    device: Device,
    db: Session,
    settings: Settings,
    owner_id: str | None = None,
    embedder: TextEmbedder | None = None,
) -> ResolutionResult:
    """Execute the 4-step manual resolution fallback chain for a device."""
    effective_owner = owner_id or device.owner_id or settings.demo_user_id
    vis_filter = _visibility_filter(settings, effective_owner)

    # 1. Attached manual on the device (ready)
    if device.manual_id:
        attached = (
            db.query(Manual)
            .filter(Manual.id == device.manual_id, Manual.status == ManualStatus.READY.value)
            .first()
        )
        if attached is not None:
            return ResolutionResult(
                manual_ids=[attached.id],
                confidence_level=ConfidenceLevel.EXACT,
                upload_prompt=False,
                resolution_note=f"Using attached manual: {attached.brand} {attached.model}".strip(),
                resolved_manual=attached,
            )

    # 2. Library manual matching brand + model -> auto-attach
    if device.brand.strip() and device.model.strip():
        matched_model = (
            db.query(Manual)
            .filter(
                Manual.status == ManualStatus.READY.value,
                Manual.source != ManualSource.GENERIC_KB.value,
                func.lower(Manual.brand) == device.brand.strip().lower(),
                func.lower(Manual.model) == device.model.strip().lower(),
                vis_filter,
            )
            .order_by(Manual.ingested_at.desc())
            .first()
        )
        if matched_model is not None:
            device.manual_id = matched_model.id
            db.commit()
            return ResolutionResult(
                manual_ids=[matched_model.id],
                confidence_level=ConfidenceLevel.EXACT,
                upload_prompt=False,
                resolution_note=f"Matched and attached library manual for {matched_model.brand} {matched_model.model}.",
                resolved_manual=matched_model,
            )

    # Future auto-fetch hook (intentionally returns None in MVP)
    fetch_official_manual(device.model)

    # 3. Library manual with the same series + device_type
    if device.series.strip():
        series_manuals = (
            db.query(Manual)
            .filter(
                Manual.status == ManualStatus.READY.value,
                Manual.source != ManualSource.GENERIC_KB.value,
                Manual.device_type == device.device_type,
                func.lower(Manual.series) == device.series.strip().lower(),
                vis_filter,
            )
            .all()
        )
        if series_manuals:
            ids = [m.id for m in series_manuals]
            primary = series_manuals[0]
            note = (
                f"Exact manual for {device.brand} {device.model} is not ready yet; "
                f"using similar {primary.series} series manual."
            )
            return ResolutionResult(
                manual_ids=ids,
                confidence_level=ConfidenceLevel.SIMILAR,
                upload_prompt=True,
                resolution_note=note,
                resolved_manual=primary,
            )

    # 4. Generic KB for the device category (auto-seed if missing)
    generic_manual = (
        db.query(Manual)
        .filter(
            Manual.status == ManualStatus.READY.value,
            Manual.source == ManualSource.GENERIC_KB.value,
            Manual.device_type == device.device_type,
        )
        .first()
    )
    if generic_manual is None:
        seed_generic_kb(db=db, settings=settings, embedder=embedder)
        generic_manual = (
            db.query(Manual)
            .filter(
                Manual.status == ManualStatus.READY.value,
                Manual.source == ManualSource.GENERIC_KB.value,
                Manual.device_type == device.device_type,
            )
            .first()
        )

    if generic_manual is not None:
        return ResolutionResult(
            manual_ids=[generic_manual.id],
            confidence_level=ConfidenceLevel.GENERIC,
            upload_prompt=True,
            resolution_note=(
                "No model-specific manual attached yet; showing general safety-checked guidance. "
                "Upload your manual for more accurate help."
            ),
            resolved_manual=generic_manual,
        )

    return ResolutionResult(
        manual_ids=[],
        confidence_level=ConfidenceLevel.GENERIC,
        upload_prompt=True,
        resolution_note="No manual or generic knowledge base found for this appliance category.",
        resolved_manual=None,
    )
