"""Aplicacion FastAPI (factory pattern).

Ejecutar::

    uvicorn src.api.main:app --reload
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from src import __version__
from src.api.dependencies import close_enrollment_service
from src.api.routers import access_logs, health, scanner, users
from src.api.scanner_service import ScannerService
from src.config import Settings, get_settings
from src.database.connection import MongoConnection
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)
from src.database.repositories.user_repository import UserRepository

logger = logging.getLogger(__name__)

FRONTEND_DIR: Path = Path(__file__).resolve().parents[2] / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Arranque/apagado ordenado de recursos compartidos."""
    logger.info("BioAccess API iniciando...")
    _ensure_indexes()
    yield
    if ScannerService.has_instance():
        ScannerService(get_settings()).stop()
    close_enrollment_service()
    if MongoConnection.has_instance():
        MongoConnection().close()
    logger.info("BioAccess API detenida.")


def _ensure_indexes() -> None:
    """Crea indices (codigo unico); tolera MongoDB apagado al inicio."""
    try:
        UserRepository().ensure_indexes()
        AccessLogRepository().ensure_indexes()
    except Exception as exc:  # noqa: BLE001 - la API debe arrancar igual
        logger.warning("No se crearon indices en MongoDB: %s", exc)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="BioAccess API",
        version=__version__,
        description="Control de acceso biometrico con Face-ID e IoT.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(users.router)
    app.include_router(access_logs.router)
    app.include_router(scanner.router)

    if FRONTEND_DIR.is_dir():
        app.mount(
            "/dashboard",
            StaticFiles(directory=FRONTEND_DIR, html=True),
            name="dashboard",
        )

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse(url="/dashboard/")

    return app


app = create_app()
