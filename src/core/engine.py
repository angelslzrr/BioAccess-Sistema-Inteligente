"""Motor de acceso: une la vision con el bus de eventos.

Flujo por frame (camino sincrono < 1000 ms)::

    Camara -> VisionPipeline -> AccessDecisionPolicy -> EventBus
                                                         |-> Arduino (SYNC)
                                                         |-> MongoDB (ASYNC)
"""

from __future__ import annotations

import logging
import threading
import time

from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus
from src.vision.models import Frame, VisionResult
from src.vision.pipeline import VisionPipeline

logger = logging.getLogger(__name__)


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
    ) -> None:
        self._pipeline = pipeline
        self._bus = event_bus
        self._cooldown = cooldown_seconds
        self._policy = policy or AccessDecisionPolicy()
        self._last_key: tuple[AccessStatus, str | None] | None = None
        self._last_time = 0.0
        self._stop = threading.Event()

    def process_frame(self, frame: Frame) -> AccessEvent | None:
        started = time.perf_counter()
        result = self._pipeline.process(frame)
        latency_ms = (time.perf_counter() - started) * 1000.0
        event = self._policy.decide(result, latency_ms)
        if event is None or self._in_cooldown(event):
            return None
        self._pipeline.reset_liveness()
        self._bus.publish(event)
        return event

    def _in_cooldown(self, event: AccessEvent) -> bool:
        """Evita publicar el mismo resultado en cada frame."""
        now = time.monotonic()
        key = (event.status, event.user_id)
        if key == self._last_key and now - self._last_time < self._cooldown:
            return True
        self._last_key, self._last_time = key, now
        return False

    def run(self, camera_index: int = 0) -> None:
        """Captura frames hasta que se llame a :meth:`stop`.

        TODO(iteracion-2): overlay de depuracion con ``cv2.imshow`` y
        medicion de FPS.
        """
        import cv2  # import diferido

        capture = cv2.VideoCapture(camera_index)
        if not capture.isOpened():
            raise RuntimeError(f"No se pudo abrir la camara {camera_index}")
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
                    continue
                self.process_frame(frame)
        finally:
            capture.release()
            self._pipeline.close()

    def stop(self) -> None:
        self._stop.set()
