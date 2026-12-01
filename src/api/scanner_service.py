"""Servicio del escaner: motor de vision en un hilo de fondo.

Ejecuta el mismo flujo que ``python -m src.main`` (Strategy + Observer
+ pausa tras ACCESO CONCEDIDO) pero sin ventanas OpenCV: cada frame se
anota con el HUD y se publica como JPEG para el streaming MJPEG del
dashboard. Es un Singleton: solo un dueno de la webcam por proceso.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from enum import Enum
from typing import Any

from src.config import Settings
from src.core.events import ClassSession
from src.core.singleton import SingletonMeta

logger = logging.getLogger(__name__)

START_TIMEOUT_SECONDS = 45.0
STOP_TIMEOUT_SECONDS = 10.0
JPEG_QUALITY = 80
MAX_READ_FAILURES = 150  # ~3 s sin frames = camara perdida
BOUNDARY = "frame"

CAMERA_ERROR = (
    "No se pudo acceder a la camara. Verifica que no este abierta en "
    "otra aplicacion e intenta de nuevo."
)
ENGINE_ERROR = "No se pudo iniciar el escaner. Revisa el servidor."


class ScannerState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    ACTIVE = "active"
    PAUSED = "paused"


class _CameraLost(RuntimeError):
    """La webcam dejo de entregar frames."""


class ScannerService(metaclass=SingletonMeta):
    """Inicia/detiene el motor de acceso y expone el video anotado."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lifecycle = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._cond = threading.Condition()
        self._jpeg: bytes | None = None
        self._seq = 0
        self._pipeline: Any = None
        self._engine: Any = None
        self._session: ClassSession | None = None
        self._error: str | None = None

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------
    @property
    def is_running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def start(self, session: ClassSession | None = None) -> dict[str, Any]:
        """Arranca el hilo y espera a que la camara este lista."""
        with self._lifecycle:
            if self.is_running:
                return self.status()
            self._session = session
            self._stop.clear()
            self._ready.clear()
            self._error = None
            self._jpeg = None
            self._thread = threading.Thread(
                target=self._run, name="bioaccess-scanner", daemon=True
            )
            self._thread.start()
            if not self._ready.wait(START_TIMEOUT_SECONDS):
                self._error = ENGINE_ERROR
                self._shutdown_locked()
            return self.status()

    def stop(self) -> dict[str, Any]:
        """Detiene el hilo y libera la webcam antes de responder."""
        with self._lifecycle:
            self._shutdown_locked()
            self._session = None
            return self.status()

    def next_student(self) -> dict[str, Any]:
        """Fuerza el paso inmediato al siguiente estudiante."""
        engine = self._engine
        if engine is not None:
            engine.skip_to_next()
        return self.status()

    def _shutdown_locked(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(STOP_TIMEOUT_SECONDS)
        self._thread = None

    def status(self) -> dict[str, Any]:
        if not self.is_running:
            state = ScannerState.STOPPED
        elif not self._ready.is_set():
            state = ScannerState.STARTING
        elif self._engine is not None and self._engine.is_paused:
            state = ScannerState.PAUSED
        else:
            state = ScannerState.ACTIVE
        engine = self._engine
        if state in (ScannerState.ACTIVE, ScannerState.PAUSED) and (
            engine is not None
        ):
            ui = engine.ui_snapshot()
        else:
            ui = {"ui_state": "waiting", "user_name": None, "countdown": None}
        session = self._session
        return {
            "state": state.value,
            "active": state in (ScannerState.ACTIVE, ScannerState.PAUSED),
            "paused": state is ScannerState.PAUSED,
            "error": self._error,
            "detector": self._settings.face_detector,
            "ui_state": ui["ui_state"],
            "user_name": ui["user_name"],
            "countdown": ui["countdown"],
            "session_week": session.week if session else None,
            "session_type": session.session_type if session else None,
            "session_label": session.label if session else None,
        }

    # ------------------------------------------------------------------
    # Galeria en caliente
    # ------------------------------------------------------------------
    def reload_gallery(self) -> bool:
        """Recarga la galeria desde MongoDB si el escaner esta activo."""
        pipeline = self._pipeline
        if pipeline is None or not self.is_running:
            return False
        try:
            from src.main import load_gallery

            pipeline.load_gallery(load_gallery(self._settings, True))
        except Exception as exc:  # noqa: BLE001 - no romper la API
            logger.warning("No se pudo recargar la galeria: %s", exc)
            return False
        return True

    # ------------------------------------------------------------------
    # Streaming MJPEG
    # ------------------------------------------------------------------
    def mjpeg_stream(self) -> Iterator[bytes]:
        """Genera partes ``multipart/x-mixed-replace`` hasta detenerse."""
        last = -1
        while self.is_running and not self._stop.is_set():
            with self._cond:
                self._cond.wait_for(
                    lambda: self._seq != last or self._stop.is_set(),
                    timeout=1.0,
                )
                data, current = self._jpeg, self._seq
            if data is None or current == last:
                continue
            last = current
            yield (
                f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                f"Content-Length: {len(data)}\r\n\r\n"
            ).encode("ascii") + data + b"\r\n"

    def _publish(self, jpeg: bytes) -> None:
        with self._cond:
            self._jpeg = jpeg
            self._seq += 1
            self._cond.notify_all()

    # ------------------------------------------------------------------
    # Hilo de fondo
    # ------------------------------------------------------------------
    def _run(self) -> None:
        capture = None
        bus = None
        try:
            from src.core.engine import AccessEngine, open_camera
            from src.core.subscribers import ArduinoObserver
            from src.iot.serial_controller import SerialController
            from src.main import build_event_bus, build_pipeline
            from src.ui.preview import CameraPreview, StatusTracker

            settings = self._settings
            self._pipeline = build_pipeline(settings, use_db=True)
            bus = build_event_bus(settings, persist=True)
            controller = SerialController(settings=settings)
            controller.connect()
            arduino_observer = ArduinoObserver(controller)
            registered_ids = self._load_session_registered_ids()
            self._engine = AccessEngine(
                self._pipeline,
                bus,
                cooldown_seconds=settings.event_cooldown_seconds,
                granted_pause_seconds=settings.granted_pause_seconds,
                session=self._session,
                registered_user_ids=registered_ids,
                on_ui_state_change=arduino_observer.on_ui_state_change,
            )
            hud = CameraPreview(
                StatusTracker(
                    granted_hold_seconds=settings.granted_pause_seconds
                ),
                draw_banner=False,
            )
            try:
                capture = open_camera(settings.camera_index)
            except RuntimeError as exc:
                logger.error("Camara no disponible: %s", exc)
                raise _CameraLost from exc
            self._ready.set()
            self._loop(capture, hud)
        except _CameraLost:
            self._error = CAMERA_ERROR
        except Exception:  # noqa: BLE001 - se reporta en /status
            logger.exception("Fallo el escaner.")
            self._error = ENGINE_ERROR
        finally:
            self._cleanup(capture, bus)

    def _loop(self, capture: Any, hud: Any) -> None:
        import cv2

        params = [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
        failures = 0
        while not self._stop.is_set():
            ok, frame = capture.read()
            if not ok:
                failures += 1
                if failures >= MAX_READ_FAILURES:
                    raise _CameraLost
                time.sleep(0.02)
                continue
            failures = 0
            report = self._engine.process_frame_report(frame)
            hud.annotate(frame, report)
            encoded, buffer = cv2.imencode(".jpg", frame, params)
            if encoded:
                self._publish(buffer.tobytes())

    def _load_session_registered_ids(self) -> set[str]:
        """Carga los estudiantes ya registrados en la sesion actual."""
        session = self._session
        if session is None:
            return set()
        try:
            from src.database.repositories.access_log_repository import (
                AccessLogRepository,
            )

            return AccessLogRepository().get_registered_user_ids(session.label)
        except Exception as exc:  # noqa: BLE001 - no bloquear inicio
            logger.warning(
                "No se pudieron cargar asistencias previas: %s", exc
            )
            return set()

    def _cleanup(self, capture: Any, bus: Any) -> None:
        """Libera webcam, modelos y bus aunque algo haya fallado."""
        if capture is not None:
            capture.release()
        if self._pipeline is not None:
            try:
                self._pipeline.close()
            except Exception:  # noqa: BLE001
                logger.exception("Error cerrando el pipeline.")
        try:
            from src.vision.mediapipe_runtime import release_analyzer

            release_analyzer()
        except Exception:  # noqa: BLE001
            logger.exception("Error liberando MediaPipe.")
        if bus is not None:
            bus.shutdown()
        try:
            from src.iot.serial_controller import SerialController

            controller = SerialController(settings=self._settings)
            if controller.is_connected:
                controller.show_waiting()
        except Exception:  # noqa: BLE001
            logger.exception("Error restableciendo estado del Arduino.")
        self._pipeline = None
        self._engine = None
        self._ready.set()  # desbloquea start() si fallo al arrancar
        with self._cond:
            self._cond.notify_all()


def get_scanner_service(settings: Settings) -> ScannerService:
    """Devuelve la unica instancia del servicio."""
    return ScannerService(settings)
