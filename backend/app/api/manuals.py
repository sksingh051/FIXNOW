"""Manual upload, confirmation, status polling, library search, and deletion endpoints."""

from __future__ import annotations

import hashlib
import logging
from typing import Annotated

import pymupdf
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db.models import Device, Manual
from app.db.session import SessionLocal, get_db
from app.ingestion.indexer import delete_manual_indexes
from app.ingestion.metadata_detector import detect_manual_metadata
from app.ingestion.service import ingest_manual_with_report
from app.ingestion.validator import ManualValidationError, validate_pdf_bytes, validate_pdf_file
from app.llm.factory import create_llm_client
from app.schemas.common import DeviceType, ManualSource, ManualStatus
from app.schemas.ingestion import ManualMetadata
from app.schemas.manuals import (
    DetectedManualMetadata,
    ManualConfirmRequest,
    ManualStatusResponse,
    ManualUploadResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/manuals", tags=["manuals"])


def _to_status_response(manual: Manual) -> ManualStatusResponse:
    return ManualStatusResponse(
        manual_id=manual.id,
        status=manual.status,
        original_filename=manual.original_filename,
        brand=manual.brand,
        model=manual.model,
        series=manual.series,
        device_type=manual.device_type,
        page_count=manual.page_count,
        chunk_count=manual.chunk_count,
        ocr_used=manual.ocr_used,
        error_message=manual.error_message,
        source=manual.source,
        source_url=manual.source_url,
        uploaded_at=manual.uploaded_at,
        ingested_at=manual.ingested_at,
    )


def _background_ingest_job(
    manual_id: str,
    pdf_path_str: str,
    metadata: ManualMetadata,
    device_id: str | None,
    settings: Settings,
    session_factory: sessionmaker,
) -> None:
    """Run manual ingestion in a FastAPI background task and attach to device when ready."""
    from pathlib import Path

    with session_factory() as db:
        try:
            report = ingest_manual_with_report(
                file_path=Path(pdf_path_str),
                metadata=metadata,
                source=ManualSource.UPLOAD,
                db=db,
                settings=settings,
                existing_manual_id=manual_id,
            )
            if report.status == ManualStatus.READY.value and device_id:
                device = db.query(Device).filter(Device.id == device_id).first()
                if device is not None:
                    device.manual_id = report.manual_id
                    db.commit()
        except Exception as exc:
            logger.exception("Background manual ingestion failed for %s: %s", manual_id, exc)


@router.post("/upload", response_model=ManualUploadResponse)
async def upload_manual(
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    device_id: Annotated[str | None, Form()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> ManualUploadResponse:
    """Validate an uploaded PDF manual, check duplicates, and auto-detect metadata."""
    settings.ensure_directories()
    owner_id = x_user_id or settings.demo_user_id
    raw_bytes = await file.read()

    try:
        validate_pdf_bytes(raw_bytes, settings)
    except ManualValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    file_hash = hashlib.sha256(raw_bytes).hexdigest()

    # Check duplicate hash in library
    existing_query = db.query(Manual).filter(Manual.file_hash == file_hash)
    if settings.library_mode == "private":
        existing_query = existing_query.filter(
            or_(Manual.source == ManualSource.SEED.value, Manual.owner_id == owner_id)
        )
    existing = existing_query.first()

    target_device: Device | None = None
    if device_id:
        target_device = db.query(Device).filter(Device.id == device_id).first()
        if target_device is None:
            raise HTTPException(status_code=404, detail="Target device not found.")

    if existing is not None and existing.status == ManualStatus.READY.value:
        if target_device is not None:
            target_device.manual_id = existing.id
            db.commit()
        return ManualUploadResponse(
            manual_id=existing.id,
            status=existing.status,
            original_filename=existing.original_filename,
            page_count=existing.page_count,
            detected_metadata=DetectedManualMetadata(
                brand=existing.brand,
                model=existing.model,
                series=existing.series,
                device_type=DeviceType(existing.device_type),
            ),
            duplicate=True,
            message="This manual is already in our library.",
        )

    # Create or reuse pending Manual record and write private PDF file
    default_type = (
        target_device.device_type if target_device is not None else DeviceType.SPLIT_AC.value
    )
    manual = existing or Manual(
        file_hash=file_hash,
        original_filename=file.filename or "uploaded_manual.pdf",
        device_type=default_type,
        status=ManualStatus.UPLOADED.value,
        source=ManualSource.UPLOAD.value,
        owner_id=owner_id,
    )
    if existing is None:
        db.add(manual)
        db.commit()
        db.refresh(manual)

    raw_path = settings.manuals_raw_dir / f"{manual.id}.pdf"
    raw_path.write_bytes(raw_bytes)

    try:
        page_count = validate_pdf_file(raw_path, settings)
    except ManualValidationError as exc:
        if raw_path.exists():
            raw_path.unlink()
        db.delete(manual)
        db.commit()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    llm_client = create_llm_client(settings)
    detected = detect_manual_metadata(raw_path, llm_client=llm_client)

    manual.page_count = page_count
    manual.brand = detected.brand
    manual.model = detected.model
    manual.series = detected.series
    if detected.device_type is not None:
        manual.device_type = detected.device_type.value
    manual.status = ManualStatus.AWAITING_CONFIRMATION.value
    db.commit()

    # Check if a ready manual with the same (brand, model) already exists
    existing_model_manual_id: str | None = None
    if detected.brand and detected.model:
        model_match = (
            db.query(Manual)
            .filter(
                Manual.id != manual.id,
                Manual.status == ManualStatus.READY.value,
                Manual.source != ManualSource.GENERIC_KB.value,
                func.lower(Manual.brand) == detected.brand.lower(),
                func.lower(Manual.model) == detected.model.lower(),
            )
            .first()
        )
        if model_match is not None:
            existing_model_manual_id = model_match.id

    mismatch_warning: str | None = None
    if (
        target_device is not None
        and detected.device_type is not None
        and detected.device_type.value != target_device.device_type
    ):
        mismatch_warning = (
            f"Detected manual type '{detected.device_type.value}' differs from your device type "
            f"'{target_device.device_type}'. You can override this before confirming."
        )

    return ManualUploadResponse(
        manual_id=manual.id,
        status=manual.status,
        original_filename=manual.original_filename,
        page_count=page_count,
        detected_metadata=detected,
        duplicate=False,
        existing_model_manual_id=existing_model_manual_id,
        device_type_mismatch_warning=mismatch_warning,
    )


@router.post("/{manual_id}/confirm", response_model=ManualStatusResponse)
def confirm_manual_ingestion(
    manual_id: str,
    payload: ManualConfirmRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> ManualStatusResponse:
    """Confirm manual metadata and launch background ingestion."""
    manual = db.query(Manual).filter(Manual.id == manual_id).first()
    if manual is None:
        raise HTTPException(status_code=404, detail="Manual not found.")

    raw_path = settings.manuals_raw_dir / f"{manual.id}.pdf"
    if not raw_path.exists():
        raise HTTPException(status_code=400, detail="Uploaded PDF file is missing on disk.")

    owner_id = x_user_id or settings.demo_user_id
    manual.brand = payload.brand.strip()
    manual.model = payload.model.strip()
    manual.series = payload.series.strip()
    manual.device_type = payload.device_type.value
    manual.status = ManualStatus.PARSING.value
    manual.error_message = None
    db.commit()
    db.refresh(manual)

    session_factory = getattr(request.app.state, "session_local", SessionLocal)
    metadata = ManualMetadata(
        brand=manual.brand,
        model=manual.model,
        series=manual.series,
        device_type=payload.device_type,
        source_url=manual.source_url,
        owner_id=owner_id,
    )
    background_tasks.add_task(
        _background_ingest_job,
        manual_id=manual.id,
        pdf_path_str=str(raw_path),
        metadata=metadata,
        device_id=payload.device_id,
        settings=settings,
        session_factory=session_factory,
    )

    return _to_status_response(manual)


@router.get("/{manual_id}/status", response_model=ManualStatusResponse)
def get_manual_status(
    manual_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> ManualStatusResponse:
    """Poll ingestion status for an uploaded or seed manual."""
    manual = db.query(Manual).filter(Manual.id == manual_id).first()
    if manual is None:
        raise HTTPException(status_code=404, detail="Manual not found.")
    return _to_status_response(manual)


@router.get("", response_model=list[ManualStatusResponse])
def search_manuals(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    device_type: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> list[ManualStatusResponse]:
    """Search processed manuals in the shared or private library."""
    owner_id = x_user_id or settings.demo_user_id
    query = db.query(Manual).filter(
        Manual.status == ManualStatus.READY.value,
        Manual.source != ManualSource.GENERIC_KB.value,
    )
    if device_type:
        query = query.filter(Manual.device_type == device_type)
    if settings.library_mode == "private":
        query = query.filter(
            or_(Manual.source == ManualSource.SEED.value, Manual.owner_id == owner_id)
        )
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Manual.brand.ilike(like),
                Manual.model.ilike(like),
                Manual.series.ilike(like),
                Manual.original_filename.ilike(like),
            )
        )

    manuals = query.order_by(Manual.brand.asc(), Manual.model.asc()).all()
    return [_to_status_response(m) for m in manuals]


@router.delete("/{manual_id}", status_code=204)
def delete_manual(
    manual_id: str,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> Response:
    """Delete an uploaded manual owned by the current user, detaching devices first."""
    owner_id = x_user_id or settings.demo_user_id
    manual = db.query(Manual).filter(Manual.id == manual_id).first()
    if manual is None:
        raise HTTPException(status_code=404, detail="Manual not found.")
    if manual.source != ManualSource.UPLOAD.value or manual.owner_id != owner_id:
        raise HTTPException(
            status_code=403,
            detail="Only manuals uploaded by your account can be deleted.",
        )

    # Detach from all devices first
    db.query(Device).filter(Device.manual_id == manual.id).update({"manual_id": None})
    db.delete(manual)
    db.commit()

    delete_manual_indexes(manual.id, qdrant_path=settings.qdrant_path, bm25_dir=settings.bm25_dir)
    raw_path = settings.manuals_raw_dir / f"{manual.id}.pdf"
    if raw_path.exists():
        raw_path.unlink()

    return Response(status_code=204)


@router.get("/{manual_id}/pages/{page_no}/image")
def get_manual_page_image(
    manual_id: str,
    page_no: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> Response:
    """Render a single cited PDF manual page as a PNG image for diagram viewing."""
    owner_id = x_user_id or settings.demo_user_id
    manual = db.query(Manual).filter(Manual.id == manual_id).first()
    if manual is None or manual.source == ManualSource.GENERIC_KB.value:
        raise HTTPException(status_code=404, detail="Manual page image not available.")
    if (
        settings.library_mode == "private"
        and manual.source == ManualSource.UPLOAD.value
        and manual.owner_id != owner_id
    ):
        raise HTTPException(status_code=403, detail="Access denied for private manual.")

    raw_path = settings.manuals_raw_dir / f"{manual.id}.pdf"
    if not raw_path.exists():
        raise HTTPException(status_code=404, detail="Manual PDF file not found.")

    with pymupdf.open(raw_path) as doc:
        if page_no < 1 or page_no > doc.page_count:
            raise HTTPException(status_code=404, detail="Page number out of range.")
        page = doc.load_page(page_no - 1)
        pixmap = page.get_pixmap(dpi=150)
        png_bytes = pixmap.tobytes("png")

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )
