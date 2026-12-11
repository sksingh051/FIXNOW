"""API routers package."""

from app.api.catalog import router as catalog_router
from app.api.devices import router as devices_router
from app.api.diagnose import router as diagnose_router
from app.api.eval import router as eval_router
from app.api.feedback import router as feedback_router
from app.api.health import router as health_router
from app.api.manuals import router as manuals_router

__all__ = [
    "catalog_router",
    "devices_router",
    "diagnose_router",
    "eval_router",
    "feedback_router",
    "health_router",
    "manuals_router",
]
