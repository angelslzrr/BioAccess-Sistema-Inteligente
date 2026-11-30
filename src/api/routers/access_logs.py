"""Auditoria de accesos (US-03, Escenario 2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.dependencies import get_access_log_repository
from src.api.schemas import AccessLogOut, AccessStatsOut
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
    session: str | None = None,
) -> list[dict[str, object]]:
    return repo.list_recent(
        limit=limit,
        status=status.value if status else None,
        session_label=session,
    )


@router.delete("")
def clear_access_logs(repo: LogRepo) -> dict[str, int]:
    """Reinicia el historial de auditoria a cero."""
    return {"deleted": repo.delete_all()}


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_access_log(event_id: str, repo: LogRepo) -> None:
    if not repo.delete_by_event_id(event_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Registro no existe")


@router.get("/stats", response_model=AccessStatsOut)
def access_stats(repo: LogRepo) -> dict[str, object]:
    return repo.stats()


@router.get("/sessions", response_model=list[str])
def list_sessions(repo: LogRepo) -> list[str]:
    return repo.list_sessions()


@router.get("/alerts", response_model=list[AccessLogOut])
def list_alerts(
    repo: LogRepo,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[dict[str, object]]:
    return repo.list_alerts(limit=limit)
