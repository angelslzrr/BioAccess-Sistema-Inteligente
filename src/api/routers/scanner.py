"""Control del escaner de asistencia facial desde el dashboard."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.api.dependencies import get_scanner
from src.api.scanner_service import BOUNDARY, ScannerService

router = APIRouter(prefix="/api/scanner", tags=["scanner"])

Scanner = Annotated[ScannerService, Depends(get_scanner)]


class ScannerStatus(BaseModel):
    state: str
    active: bool
    paused: bool
    error: str | None = None
    detector: str


@router.post("/start", response_model=ScannerStatus)
def start_scanner(scanner: Scanner) -> dict[str, object]:
    result = scanner.start()
    if result["error"]:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, str(result["error"])
        )
    return result


@router.post("/stop", response_model=ScannerStatus)
def stop_scanner(scanner: Scanner) -> dict[str, object]:
    return scanner.stop()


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
