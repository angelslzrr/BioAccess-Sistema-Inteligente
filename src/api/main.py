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
from src.api.routers import access_logs, health, users
from src.config import Settings, get_settings
from src.database.connection import MongoConnection

logger = logging.getLogger(__name__)

FRONTEND_DIR: Path = Path(__file__).resolve().parents[2] / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Arranque/apagado ordenado de recursos compartidos."""
    logger.info("BioAccess API iniciando...")
    yield
    if MongoConnection.has_instance():
        MongoConnection().close()
    logger.info("BioAccess API detenida.")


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
