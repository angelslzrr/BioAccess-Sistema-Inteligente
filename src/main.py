"""Punto de entrada del motor de acceso.

Uso::

    python -m src.main --simulate   # demo sin camara (Observer + IoT)
    python -m src.main              # camara real, sin ventana
    python -m src.main --camera --mock-iot   # ventana de prueba
    python -m src.main --enroll "Nombre Apellido"   # enrolar rostro
"""

from __future__ import annotations

import argparse
import logging
import re
import time
from typing import TYPE_CHECKING

from src.config import Settings, get_settings
from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus
from src.core.subscribers import (
    ArduinoObserver,
    LoggingObserver,
    MongoAccessLogObserver,
)
from src.iot.serial_controller import SerialController

if TYPE_CHECKING:
    from src.vision.models import GalleryEntry
    from src.vision.pipeline import VisionPipeline

logger = logging.getLogger("bioaccess")


def build_event_bus(settings: Settings, persist: bool = True) -> EventBus:
    """Composition root: conecta los observadores al bus."""
    bus = EventBus(max_workers=settings.event_workers)
    bus.subscribe(ArduinoObserver(SerialController(settings=settings)))
    bus.subscribe(LoggingObserver())
    if persist:
        bus.subscribe(MongoAccessLogObserver())
    return bus


def run_simulation(settings: Settings, persist: bool) -> None:
    """Publica eventos sinteticos para validar el flujo extremo a extremo.

    Ejecuta exactamente lo mismo que hara el motor real, pero sin
    camara: Observer -> Serial (mock o real) -> MongoDB.
    """
    demo_events = [
        AccessEvent(status=AccessStatus.SCANNING),
        AccessEvent(
            status=AccessStatus.GRANTED,
            user_id="demo-001",
            full_name="Angel Salazar",
            similarity=0.97,
            liveness_score=1.0,
        ),
        AccessEvent(status=AccessStatus.DENIED, reason="No reconocido"),
        AccessEvent(
            status=AccessStatus.SPOOF_DETECTED,
            reason="Sin parpadeo (posible foto)",
        ),
        AccessEvent(status=AccessStatus.SCANNING),
    ]
    with build_event_bus(settings, persist=persist) as bus:
        for event in demo_events:
            bus.publish(event)
            time.sleep(1.0)
    SerialController().disconnect()


def build_pipeline(
    settings: Settings,
    detector: str | None = None,
    liveness: str | None = None,
    use_db: bool = True,
) -> VisionPipeline:
    """Composition root de vision: Strategy + galeria (Mongo/JSON)."""
    from src.vision.matcher import EmbeddingMatcher
    from src.vision.pipeline import VisionPipeline
    from src.vision.registry import (
        detector_registry,
        encoder_registry,
        liveness_registry,
        load_builtin_strategies,
    )
    from src.vision.similarity import create_metric

    load_builtin_strategies()
    pipeline = VisionPipeline(
        detector=detector_registry.create(detector or settings.face_detector),
        liveness=liveness_registry.create(
            liveness or settings.liveness_strategy
        ),
        encoder=encoder_registry.create(settings.face_encoder),
        matcher=EmbeddingMatcher(
            settings.match_threshold,
            create_metric(settings.similarity_metric),
        ),
    )
    gallery = load_gallery(settings, use_db)
    if not gallery:
        logger.warning(
            "Galeria vacia: todos seran DENIED. Matricule desde el "
            "dashboard o use --enroll \"Nombre\"."
        )
    pipeline.load_gallery(gallery)
    return pipeline


def load_gallery(settings: Settings, use_db: bool) -> list[GalleryEntry]:
    """MongoDB es la fuente principal; el JSON solo es respaldo.

    Con ``--no-db`` se usa solo ``data/gallery.json``. Si MongoDB no
    responde se avisa y se recurre al JSON para no frenar el motor.
    """
    from src.vision.gallery_store import LocalGalleryStore

    if use_db:
        try:
            from src.database.repositories.user_repository import (
                UserRepository,
            )
            from src.vision.gallery_store import MongoGalleryStore

            entries = MongoGalleryStore(UserRepository()).load()
            logger.info(
                "Galeria cargada desde MongoDB: %d embeddings.",
                len(entries),
            )
            return entries
        except Exception as exc:  # noqa: BLE001 - respaldo local
            logger.warning(
                "MongoDB no disponible (%s). Usando respaldo %s.",
                exc,
                settings.gallery_path,
            )
    entries = LocalGalleryStore(settings.gallery_path).load()
    logger.info(
        "Galeria cargada desde %s: %d embeddings.",
        settings.gallery_path,
        len(entries),
    )
    return entries


def run_camera(
    settings: Settings,
    preview: bool = False,
    persist: bool = True,
    detector: str | None = None,
    liveness: str | None = None,
    use_db: bool = True,
) -> None:
    """Arranca el motor con camara real (con o sin ventana OpenCV)."""
    from src.core.engine import AccessEngine
    from src.vision.mediapipe_runtime import release_analyzer

    pipeline = build_pipeline(settings, detector, liveness, use_db)
    window = None
    if preview:
        from src.ui.preview import CameraPreview, StatusTracker

        window = CameraPreview(
            StatusTracker(
                granted_hold_seconds=settings.granted_pause_seconds
            )
        )
    with build_event_bus(settings, persist=persist) as bus:
        controller = SerialController(settings=settings)
        controller.connect()
        arduino_observer = ArduinoObserver(controller)
        engine = AccessEngine(
            pipeline,
            bus,
            cooldown_seconds=settings.event_cooldown_seconds,
            granted_pause_seconds=settings.granted_pause_seconds,
            on_ui_state_change=arduino_observer.on_ui_state_change,
        )
        try:
            engine.run(settings.camera_index, on_frame=window)
        except KeyboardInterrupt:
            engine.stop()
        finally:
            if window is not None:
                window.close()
            release_analyzer()
    SerialController().disconnect()


def run_enroll(
    settings: Settings,
    full_name: str,
    samples: int,
    detector: str | None = None,
) -> None:
    """Captura embeddings de una persona y los guarda en la galeria."""
    from src.ui.enroll import capture_embeddings
    from src.vision.gallery_store import LocalGalleryStore
    from src.vision.mediapipe_runtime import release_analyzer
    from src.vision.registry import (
        detector_registry,
        encoder_registry,
        load_builtin_strategies,
    )

    load_builtin_strategies()
    face_detector = detector_registry.create(
        detector or settings.face_detector
    )
    encoder = encoder_registry.create(settings.face_encoder)
    try:
        embeddings = capture_embeddings(
            face_detector, encoder, settings.camera_index, samples
        )
    finally:
        face_detector.close()
        release_analyzer()
    if not embeddings:
        logger.warning("Enrolamiento cancelado; no se guardo nada.")
        return
    slug = re.sub(r"[^a-z0-9]+", "-", full_name.lower()).strip("-")
    store = LocalGalleryStore(settings.gallery_path)
    total = store.add_samples(f"local-{slug}", full_name, embeddings)
    logger.info(
        "Guardadas %d muestras de '%s' en %s (total galeria: %d).",
        len(embeddings), full_name, store.path, total,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Motor BioAccess")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Publica eventos de prueba sin usar la camara.",
    )
    parser.add_argument(
        "--camera",
        action="store_true",
        help="Webcam con ventana OpenCV (usa MongoDB salvo --no-db).",
    )
    parser.add_argument(
        "--mock-iot",
        action="store_true",
        help="Fuerza el Arduino simulado (sin puerto COM).",
    )
    parser.add_argument(
        "--enroll",
        metavar="NOMBRE",
        help="Enrola un rostro con la camara y sale.",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=5,
        help="Muestras a capturar con --enroll (por defecto 5).",
    )
    parser.add_argument(
        "--detector",
        help="Estrategia de deteccion: mediapipe | haar.",
    )
    parser.add_argument(
        "--liveness",
        help="Estrategia de vitalidad: blink | three_fingers | "
        "blink_then_fingers.",
    )
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="Sin MongoDB: galeria desde data/gallery.json y sin "
        "registrar eventos.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    if args.mock_iot:
        settings = settings.model_copy(update={"serial_mock": True})
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
    if args.simulate:
        run_simulation(settings, persist=not args.no_db)
    elif args.enroll:
        run_enroll(settings, args.enroll, args.samples, args.detector)
    elif args.camera:
        run_camera(
            settings,
            preview=True,
            persist=not args.no_db,
            detector=args.detector,
            liveness=args.liveness,
            use_db=not args.no_db,
        )
    else:
        run_camera(
            settings,
            persist=not args.no_db,
            detector=args.detector,
            liveness=args.liveness,
            use_db=not args.no_db,
        )


if __name__ == "__main__":
    main()
