"""Auditoria de accesos (US-03, Escenario 2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.api.dependencies import get_access_log_repository
from src.api.schemas import AccessLogOut
from src.core.events import AccessStatus
from src.database.repositories.access_log_repository import (
    AccessLogRepository,
)

router = APIRouter(prefix="/api/access-logs", tags=["audit"])

LogRepo = Annotated[AccessLogRepository, Depends(get_access_log_repository)]


@router.get("", response_model=list[AccessLogOut])
def list_access_logs(
    repo: LogRepo,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    status: AccessStatus | None = None,
) -> list[dict[str, object]]:
    return repo.list_recent(
        limit=limit, status=status.value if status else None
    )


@router.get("/alerts", response_model=list[AccessLogOut])
def list_alerts(
    repo: LogRepo,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[dict[str, object]]:
    return repo.list_alerts(limit=limit)
