"""Motor de acceso: une la vision con el bus de eventos.

Flujo por frame (camino sincrono < 1000 ms)::

    Camara -> VisionPipeline -> AccessDecisionPolicy -> EventBus
                                                         |-> Arduino (SYNC)
                                                         |-> MongoDB (ASYNC)
"""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any

from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus, ClassSession
from src.vision.models import Frame, VisionResult
from src.vision.pipeline import VisionPipeline

logger = logging.getLogger(__name__)

CAPTURE_WIDTH = 640
CAPTURE_HEIGHT = 480
SPOOF_DEFAULT_REASON = "Posible suplantación (falló prueba de vida)"


@dataclass(frozen=True, slots=True)
class FrameReport:
    """Detalle de un frame procesado (para overlays y metricas)."""

    result: VisionResult
    latency_ms: float
    event: AccessEvent | None = None
    already_registered_name: str | None = None


FrameCallback = Callable[[Frame, FrameReport], bool]
"""Se invoca por frame; devolver ``True`` detiene el motor."""

UiStateCallback = Callable[[str, str | None], None]
"""Se invoca al cambiar el estado en vivo (espera, 3 dedos, duplicado)."""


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
                reason=liveness.reason or SPOOF_DEFAULT_REASON,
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
        session: ClassSession | None = None,
        registered_user_ids: Iterable[str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        no_face_release_frames: int = 6,
        min_pause_seconds: float = 1.0,
        failed_hold_seconds: float = 3.5,
        on_ui_state_change: UiStateCallback | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._bus = event_bus
        self._cooldown = cooldown_seconds
        self._granted_pause = granted_pause_seconds
        self._failed_hold = failed_hold_seconds
        self._session = session
        self._deduplicate = (
            session is not None or registered_user_ids is not None
        )
        self._registered_users: set[str] = set(registered_user_ids or ())
        self._clock = clock
        self._no_face_release = no_face_release_frames
        self._min_pause = min_pause_seconds
        self._paused_until = 0.0
        self._paused_at = 0.0
        self._no_face_streak = 0
        self._policy = policy or AccessDecisionPolicy()
        self._last_key: tuple[AccessStatus, str | None] | None = None
        self._last_time = 0.0
        self._stop = threading.Event()
        self._state_lock = threading.Lock()
        self._ui_state = "waiting"
        self._hold_state: str | None = None
        self._ui_user_name: str | None = None
        self._on_ui_state_change = on_ui_state_change
        self._last_iot_ui: tuple[str, str | None] = ("waiting", None)

    @property
    def is_paused(self) -> bool:
        """``True`` durante la pausa posterior a una validacion."""
        with self._state_lock:
            return self._clock() < self._paused_until

    def ui_snapshot(self) -> dict[str, Any]:
        """Estado detallado para el HUD del dashboard."""
        with self._state_lock:
            now = self._clock()
            if self._hold_state is not None and now < self._paused_until:
                remaining = max(math.ceil(self._paused_until - now), 1)
                return {
                    "ui_state": self._hold_state,
                    "user_name": self._ui_user_name,
                    "countdown": remaining,
                }
            return {
                "ui_state": self._ui_state,
                "user_name": None,
                "countdown": None,
            }

    def skip_to_next(self) -> None:
        """Fuerza el regreso inmediato al estado de espera."""
        with self._state_lock:
            self._clear_hold_locked()
            self._last_key = None
            self._last_time = 0.0
        self._pipeline.reset_liveness()
        self._notify_ui_state("waiting")

    def _notify_ui_state(
        self, state: str, user_name: str | None = None
    ) -> None:
        """Sincroniza estados en vivo (espera, 3 dedos, duplicado) con IoT."""
        normalized = "waiting" if state == "blink" else state
        key = (normalized, user_name)
        with self._state_lock:
            if key == self._last_iot_ui:
                return
            self._last_iot_ui = key
        callback = self._on_ui_state_change
        if callback is None:
            return
        if normalized in ("waiting", "three_fingers", "already_registered"):
            try:
                callback(normalized, user_name)
            except Exception as exc:  # noqa: BLE001 - no frenar vision
                logger.warning("Error sincronizando estado IoT: %s", exc)

    def _mark_iot_state(
        self, state: str, user_name: str | None = None
    ) -> None:
        with self._state_lock:
            self._last_iot_ui = (state, user_name)

    def _clear_hold_locked(self) -> None:
        self._paused_until = 0.0
        self._paused_at = 0.0
        self._no_face_streak = 0
        self._hold_state = None
        self._ui_state = "waiting"
        self._ui_user_name = None

    def _enter_hold(
        self,
        state: str,
        user_name: str | None,
        duration: float,
        now: float,
    ) -> None:
        with self._state_lock:
            if duration > 0:
                self._hold_state = state
                self._ui_user_name = user_name
                self._paused_at = now
                self._paused_until = now + duration
                self._no_face_streak = 0
            else:
                self._clear_hold_locked()

    def _handle_pause(self, frame: Frame, now: float) -> bool:
        """Gestiona la pausa activa. Devuelve ``True`` si sigue pausado."""
        released = False
        with self._state_lock:
            if now >= self._paused_until:
                if self._hold_state is not None:
                    self._clear_hold_locked()
                    released = True
                else:
                    return False
        if released:
            self._notify_ui_state("waiting")
            return False
        with self._state_lock:
            can_release = (
                self._hold_state in ("granted", "already_registered")
                and (now - self._paused_at) >= self._min_pause
            )
        if can_release and not self._pipeline.has_face(frame):
            with self._state_lock:
                self._no_face_streak += 1
                if self._no_face_streak >= self._no_face_release:
                    self._clear_hold_locked()
                    released = True
            if released:
                self._notify_ui_state("waiting")
                return True
        elif can_release:
            with self._state_lock:
                self._no_face_streak = 0
        return True

    def _update_scanning_ui(self, result: VisionResult) -> None:
        if not result.has_face:
            new_state = "waiting"
        else:
            liveness = result.liveness
            reason = (
                liveness.reason.lower()
                if liveness is not None and liveness.reason
                else ""
            )
            if (
                liveness is not None
                and (liveness.strategy == "three_fingers" or "dedos" in reason)
            ):
                new_state = "three_fingers"
            else:
                new_state = "blink"
        with self._state_lock:
            self._ui_state = new_state
            if new_state == "waiting":
                self._ui_user_name = None
        self._notify_ui_state(new_state)

    def _stamp_session(self, event: AccessEvent) -> AccessEvent:
        if self._session is None:
            return event
        return replace(
            event,
            session_week=self._session.week,
            session_type=self._session.session_type,
            session_label=self._session.label,
        )

    def process_frame(self, frame: Frame) -> AccessEvent | None:
        return self.process_frame_report(frame).event

    def process_frame_report(self, frame: Frame) -> FrameReport:
        """Como :meth:`process_frame` pero con el detalle del frame."""
        now = self._clock()
        if self._handle_pause(frame, now):
            return FrameReport(VisionResult(face=None), 0.0, None)
        started = time.perf_counter()
        result = self._pipeline.process(frame)
        pipeline_ms = (time.perf_counter() - started) * 1000.0
        self._update_scanning_ui(result)
        event = self._policy.decide(result, pipeline_ms)
        if event is None:
            return FrameReport(result, pipeline_ms, None)
        event = self._stamp_session(event)
        if (
            event.is_granted
            and self._deduplicate
            and event.user_id is not None
            and event.user_id in self._registered_users
        ):
            self._pipeline.reset_liveness()
            self._enter_hold(
                "already_registered",
                event.full_name,
                self._granted_pause,
                self._clock(),
            )
            self._notify_ui_state("already_registered", event.full_name)
            return FrameReport(
                result,
                pipeline_ms,
                None,
                already_registered_name=event.full_name,
            )
        if self._in_cooldown(event):
            return FrameReport(result, pipeline_ms, None)
        self._pipeline.reset_liveness()
        self._bus.publish(event)  # incluye el camino SYNC (Arduino)
        if event.is_granted:
            if self._deduplicate and event.user_id is not None:
                self._registered_users.add(event.user_id)
            self._mark_iot_state("granted", event.full_name)
            self._enter_hold(
                "granted",
                event.full_name,
                self._granted_pause,
                self._clock(),
            )
        else:
            self._mark_iot_state("failed", None)
            self._enter_hold("failed", None, self._failed_hold, self._clock())
        total_ms = (time.perf_counter() - started) * 1000.0
        return FrameReport(result, total_ms, event)

    def _in_cooldown(self, event: AccessEvent) -> bool:
        """Evita publicar el mismo resultado en cada frame."""
        now = self._clock()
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
