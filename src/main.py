"""Punto de entrada del motor de acceso.

Uso::

    python -m src.main --simulate   # demo sin camara (Observer + IoT)
    python -m src.main              # camara real (iteracion 2)
"""

from __future__ import annotations

import argparse
import logging
import time

from src.config import Settings, get_settings
from src.core.event_bus import EventBus
from src.core.events import AccessEvent, AccessStatus
from src.core.subscribers import (
    ArduinoObserver,
    LoggingObserver,
    MongoAccessLogObserver,
)
from src.iot.serial_controller import SerialController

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


def run_camera(settings: Settings) -> None:
    """Arranca el motor con camara real.

    TODO(iteracion-2): inyectar un ``FaceEncoderStrategy`` concreto y
    cargar la galeria desde ``UserRepository.get_gallery()``.
    """
    from src.core.engine import AccessEngine
    from src.vision.matcher import EmbeddingMatcher
    from src.vision.pipeline import VisionPipeline
    from src.vision.registry import (
        detector_registry,
        liveness_registry,
        load_builtin_strategies,
    )

    load_builtin_strategies()
    pipeline = VisionPipeline(
        detector=detector_registry.create(settings.face_detector),
        liveness=liveness_registry.create(settings.liveness_strategy),
        matcher=EmbeddingMatcher(settings.match_threshold),
    )
    with build_event_bus(settings) as bus:
        engine = AccessEngine(
            pipeline, bus, cooldown_seconds=settings.event_cooldown_seconds
        )
        try:
            engine.run(settings.camera_index)
        except KeyboardInterrupt:
            engine.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Motor BioAccess")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Publica eventos de prueba sin usar la camara.",
    )
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="No registrar eventos en MongoDB.",
    )
    args = parser.parse_args()

    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
    if args.simulate:
        run_simulation(settings, persist=not args.no_db)
    else:
        run_camera(settings)


if __name__ == "__main__":
    main()
