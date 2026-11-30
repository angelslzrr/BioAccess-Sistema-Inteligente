"""Motor de acceso: une la vision con el bus de eventos.

Flujo por frame (camino sincrono < 1000 ms)::

    Camara -> VisionPipeline -> AccessDecisionPolicy -> EventBus
                                                         |-> Arduino (SYNC)
                                                         |-> MongoDB (ASYNC)
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus
from src.vision.models import Frame, VisionResult
from src.vision.pipeline import VisionPipeline

logger = logging.getLogger(__name__)

CAPTURE_WIDTH = 640
CAPTURE_HEIGHT = 480


@dataclass(frozen=True, slots=True)
class FrameReport:
    """Detalle de un frame procesado (para overlays y metricas)."""

    result: VisionResult
    latency_ms: float
    event: AccessEvent | None = None


FrameCallback = Callable[[Frame, FrameReport], bool]
"""Se invoca por frame; devolver ``True`` detiene el motor."""


def open_camera(camera_index: int = 0) -> Any:
    """Abre la webcam a 640x480 (menos pixeles = menos latencia en CPU).

    En Windows se prueba primero DirectShow, que abre mucho mas rapido
    que el backend por defecto (MSMF).
    """
    import cv2  # import diferido

    backends = [cv2.CAP_ANY]
    if sys.platform == "win32":
        backends.insert(0, cv2.CAP_DSHOW)
    for backend in backends:
        capture = cv2.VideoCapture(camera_index, backend)
        if capture.isOpened():
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, CAPTURE_WIDTH)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, CAPTURE_HEIGHT)
            return capture
        capture.release()
    raise RuntimeError(f"No se pudo abrir la camara {camera_index}")


class AccessDecisionPolicy:
    """Traduce un :class:`VisionResult` en un :class:`AccessEvent`.

    Regla de seguridad (minimizar Falsos Positivos): ante cualquier duda
    el resultado es DENEGADO, nunca PERMITIDO.
    """

    def decide(
        self,
        result: VisionResult,
        latency_ms: float | None = None,
    ) -> AccessEvent | None:
        if not result.has_face or result.liveness is None:
            return None
        liveness = result.liveness
        if not liveness.is_conclusive:
            return None  # seguir escaneando
        if not liveness.is_live:
            return AccessEvent(
                status=AccessStatus.SPOOF_DETECTED,
                liveness_score=liveness.score,
                reason=liveness.reason or "Vitalidad no verificada",
                latency_ms=latency_ms,
            )
        match = result.match
        if match is None or not match.is_match:
            return AccessEvent(
                status=AccessStatus.DENIED,
                similarity=match.similarity if match else None,
                liveness_score=liveness.score,
                reason="No reconocido",
                latency_ms=latency_ms,
            )
        return AccessEvent(
            status=AccessStatus.GRANTED,
            user_id=match.user_id,
            full_name=match.full_name,
            similarity=match.similarity,
            liveness_score=liveness.score,
            latency_ms=latency_ms,
        )


class AccessEngine:
    """Bucle principal de captura y decision."""

    def __init__(
        self,
        pipeline: VisionPipeline,
        event_bus: EventBus,
        cooldown_seconds: float = 3.0,
        policy: AccessDecisionPolicy | None = None,
        granted_pause_seconds: float = 0.0,
    ) -> None:
        self._pipeline = pipeline
        self._bus = event_bus
        self._cooldown = cooldown_seconds
        self._granted_pause = granted_pause_seconds
        self._paused_until = 0.0
        self._policy = policy or AccessDecisionPolicy()
        self._last_key: tuple[AccessStatus, str | None] | None = None
        self._last_time = 0.0
        self._stop = threading.Event()

    @property
    def is_paused(self) -> bool:
        """``True`` durante la pausa posterior a un ACCESO CONCEDIDO."""
        return time.monotonic() < self._paused_until

    def process_frame(self, frame: Frame) -> AccessEvent | None:
        return self.process_frame_report(frame).event

    def process_frame_report(self, frame: Frame) -> FrameReport:
        """Como :meth:`process_frame` pero con el detalle del frame."""
        if time.monotonic() < self._paused_until:
            # Pausa tras ACCESO CONCEDIDO: no se procesa ni se registra.
            return FrameReport(VisionResult(face=None), 0.0, None)
        started = time.perf_counter()
        result = self._pipeline.process(frame)
        pipeline_ms = (time.perf_counter() - started) * 1000.0
        event = self._policy.decide(result, pipeline_ms)
        if event is None or self._in_cooldown(event):
            return FrameReport(result, pipeline_ms, None)
        self._pipeline.reset_liveness()
        self._bus.publish(event)  # incluye el camino SYNC (Arduino)
        if event.is_granted and self._granted_pause > 0:
            self._paused_until = time.monotonic() + self._granted_pause
        total_ms = (time.perf_counter() - started) * 1000.0
        return FrameReport(result, total_ms, event)

    def _in_cooldown(self, event: AccessEvent) -> bool:
        """Evita publicar el mismo resultado en cada frame."""
        now = time.monotonic()
        key = (event.status, event.user_id)
        if key == self._last_key and now - self._last_time < self._cooldown:
            return True
        self._last_key, self._last_time = key, now
        return False

    def run(
        self,
        camera_index: int = 0,
        on_frame: FrameCallback | None = None,
    ) -> None:
        """Captura frames hasta :meth:`stop` o hasta que ``on_frame``
        devuelva ``True`` (p. ej. el usuario cierra la ventana).
        """
        capture = open_camera(camera_index)
        logger.info(
            "Motor iniciado (detector=%s, vitalidad=%s).",
            self._pipeline.detector_name,
            self._pipeline.liveness_name,
        )
        try:
            while not self._stop.is_set():
                ok, frame = capture.read()
                if not ok:
                    logger.warning("Frame no disponible.")
                    time.sleep(0.01)
                    continue
                report = self.process_frame_report(frame)
                if on_frame is not None and on_frame(frame, report):
                    break
        finally:
            capture.release()
            self._pipeline.close()

    def stop(self) -> None:
        self._stop.set()
