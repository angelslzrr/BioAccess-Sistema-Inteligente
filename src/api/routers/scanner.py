"""Control del escaner de asistencia facial desde el dashboard."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.api.dependencies import get_scanner
from src.api.scanner_service import BOUNDARY, ScannerService
from src.core.events import ClassSession

router = APIRouter(prefix="/api/scanner", tags=["scanner"])

Scanner = Annotated[ScannerService, Depends(get_scanner)]


class ScannerStartRequest(BaseModel):
    week: int = Field(ge=1, le=16)
    session_type: Literal["Teoría", "Práctica"]


class ScannerStatus(BaseModel):
    state: str
    active: bool
    paused: bool
    error: str | None = None
    detector: str
    ui_state: str = "waiting"
    user_name: str | None = None
    countdown: int | None = None
    session_week: int | None = None
    session_type: str | None = None
    session_label: str | None = None


@router.post("/start", response_model=ScannerStatus)
def start_scanner(
    scanner: Scanner,
    payload: Annotated[ScannerStartRequest | None, Body()] = None,
) -> dict[str, object]:
    session = (
        ClassSession(week=payload.week, session_type=payload.session_type)
        if payload is not None
        else None
    )
    result = scanner.start(session=session)
    if result["error"]:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, str(result["error"])
        )
    return result


@router.post("/stop", response_model=ScannerStatus)
def stop_scanner(scanner: Scanner) -> dict[str, object]:
    return scanner.stop()


@router.post("/next", response_model=ScannerStatus)
def next_student(scanner: Scanner) -> dict[str, object]:
    return scanner.next_student()


@router.get("/status", response_model=ScannerStatus)
def scanner_status(scanner: Scanner) -> dict[str, object]:
    return scanner.status()


@router.get("/stream")
def scanner_stream(scanner: Scanner) -> StreamingResponse:
    if not scanner.is_running:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "La toma de asistencia esta detenida"
        )
    return StreamingResponse(
        scanner.mjpeg_stream(),
        media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        headers={"Cache-Control": "no-store"},
    )
