"""Servicio de enrolamiento: foto -> deteccion -> alineacion -> SFace.

Reutiliza las mismas estrategias (Strategy) del motor de camara, por lo
que el vector guardado en MongoDB es identico al que se compara luego.
La imagen cruda solo vive en memoria durante la peticion (privacidad).
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import numpy as np

from src.config import Settings
from src.vision.interfaces import (
    EncodingError,
    FaceDetectorStrategy,
    FaceEncoderStrategy,
)
from src.vision.models import Embedding, Frame

logger = logging.getLogger(__name__)

MAX_SIDE_PX: int = 1280


class EnrollmentError(ValueError):
    """La foto no sirve para enrolar (decodificacion, rostro, etc.)."""


class EnrollmentService:
    """Convierte bytes de una imagen en un embedding facial."""

    def __init__(
        self,
        detector: FaceDetectorStrategy,
        encoder: FaceEncoderStrategy,
    ) -> None:
        self._detector = detector
        self._encoder = encoder
        # El analizador de MediaPipe es compartido: se serializa.
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Settings) -> EnrollmentService:
        from src.vision.registry import (
            detector_registry,
            encoder_registry,
            load_builtin_strategies,
        )

        load_builtin_strategies()
        return cls(
            detector_registry.create(settings.face_detector),
            encoder_registry.create(settings.face_encoder),
        )

    def extract_embedding(self, image_bytes: bytes) -> Embedding:
        """Pipeline real: decode -> detect -> align -> SFace."""
        frame = self._decode(image_bytes)
        with self._lock:
            faces = self._detector.detect(frame)
            if not faces:
                raise EnrollmentError(
                    "No se detecto ningun rostro. Use una foto frontal, "
                    "bien iluminada y sin lentes oscuros."
                )
            try:
                return self._encoder.encode(frame, faces[0])
            except EncodingError as exc:
                raise EnrollmentError(
                    f"No se pudo alinear el rostro: {exc}"
                ) from exc

    @staticmethod
    def _decode(image_bytes: bytes) -> Frame:
        import cv2  # import diferido

        buffer = np.frombuffer(image_bytes, dtype=np.uint8)
        frame: Any = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        if frame is None:
            raise EnrollmentError("El archivo no es una imagen valida.")
        height, width = frame.shape[:2]
        scale = MAX_SIDE_PX / max(height, width)
        if scale < 1.0:
            frame = cv2.resize(
                frame,
                (int(width * scale), int(height * scale)),
                interpolation=cv2.INTER_AREA,
            )
        return frame

    def close(self) -> None:
        self._detector.close()
        self._encoder.close()
