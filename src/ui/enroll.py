"""Enrolamiento por camara: captura embeddings (no guarda fotos)."""

from __future__ import annotations

import logging

from src.core.engine import open_camera
from src.vision.interfaces import (
    EncodingError,
    FaceDetectorStrategy,
    FaceEncoderStrategy,
)
from src.vision.models import Embedding

logger = logging.getLogger(__name__)

WINDOW_NAME = "BioAccess - Enrolamiento (SPACE captura, q cancela)"
_SPACE, _ESC = 32, 27


def capture_embeddings(
    detector: FaceDetectorStrategy,
    encoder: FaceEncoderStrategy,
    camera_index: int,
    samples: int,
) -> list[Embedding]:
    """Muestra la camara y captura ``samples`` embeddings con SPACE.

    Devuelve lista vacia si el usuario cancela con ``q`` / ESC.
    """
    import cv2

    capture = open_camera(camera_index)
    embeddings: list[Embedding] = []
    message = "Mire a la camara y pulse SPACE"
    try:
        while len(embeddings) < samples:
            ok, frame = capture.read()
            if not ok:
                continue
            faces = detector.detect(frame)
            clean = frame.copy()  # el encoder no debe ver el recuadro
            if faces:
                box = faces[0].box
                cv2.rectangle(
                    frame, (box.x, box.y),
                    (box.x + box.width, box.y + box.height),
                    (255, 170, 0), 2,
                )
            cv2.putText(
                frame, f"{len(embeddings)}/{samples}  {message}", (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2,
            )
            cv2.imshow(WINDOW_NAME, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (_ESC, ord("q")):
                return []
            if key != _SPACE:
                continue
            if not faces:
                message = "No se detecta rostro"
                continue
            try:
                embeddings.append(encoder.encode(clean, faces[0]))
                message = "OK. Cambie un poco el angulo/luz"
            except EncodingError as exc:
                message = "Fallo: reintente"
                logger.warning("Muestra descartada: %s", exc)
    finally:
        capture.release()
        cv2.destroyAllWindows()
    return embeddings
