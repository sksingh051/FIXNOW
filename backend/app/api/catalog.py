"""Model catalog endpoint (`GET /catalog/models`) for searchable dropdowns."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Manual
from app.db.session import get_db
from app.schemas.common import ManualSource, ManualStatus
from app.schemas.passport import CatalogModelItem

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/models", response_model=list[CatalogModelItem])
def list_catalog_models(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    device_type: Annotated[str | None, Query()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> list[CatalogModelItem]:
    """Return available appliance brand/model entries backed by ready manuals."""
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

    manuals = query.order_by(Manual.brand.asc(), Manual.model.asc()).all()
    return [
        CatalogModelItem(
            manual_id=m.id,
            brand=m.brand,
            model=m.model,
            series=m.series,
            device_type=m.device_type,
            source=m.source,
            page_count=m.page_count,
        )
        for m in manuals
    ]
