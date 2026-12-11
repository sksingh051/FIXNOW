"""FastAPI application entrypoint for FixIt."""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker

from app.api import (
    catalog_router,
    devices_router,
    diagnose_router,
    eval_router,
    feedback_router,
    health_router,
    manuals_router,
)
from app.config import Settings, get_settings
from app.db.session import create_db_engine, get_db, init_db


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    app_engine = create_db_engine(cfg.database_url)
    app_session_local = sessionmaker(
        bind=app_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        cfg.ensure_directories()
        init_db(app_engine)
        yield

    application = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        description="Symptom-First Appliance Repair Assistant API",
        lifespan=lifespan,
    )

    application.state.settings = cfg
    application.state.engine = app_engine
    application.state.session_local = app_session_local

    def _override_get_settings() -> Settings:
        return cfg

    def _override_get_db() -> Generator[Session, None, None]:
        db = app_session_local()
        try:
            yield db
        finally:
            db.close()

    if settings is not None:
        application.dependency_overrides[get_settings] = _override_get_settings
        application.dependency_overrides[get_db] = _override_get_db

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for router in (
        health_router,
        devices_router,
        diagnose_router,
        feedback_router,
        manuals_router,
        catalog_router,
        eval_router,
    ):
        application.include_router(router)

    return application


app = create_app()
