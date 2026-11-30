"""Contexto del patron Strategy: orquesta deteccion -> vitalidad -> match.

Las estrategias se inyectan por constructor y pueden reemplazarse en
caliente (``set_detector`` / ``set_liveness``) sin reiniciar el motor.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence

from src.vision.interfaces import (
    EncodingError,
    FaceDetectorStrategy,
    FaceEncoderStrategy,
    LivenessStrategy,
)
from src.vision.matcher import EmbeddingMatcher
from src.vision.models import Frame, GalleryEntry, MatchResult, VisionResult


class VisionPipeline:
    """Procesa un frame y devuelve un :class:`VisionResult`.

    No conoce Arduino ni MongoDB (SRP): solo produce resultados. El
    motor de ``src.core`` los convierte en eventos de acceso.
    """

    def __init__(
        self,
        detector: FaceDetectorStrategy,
        liveness: LivenessStrategy,
        encoder: FaceEncoderStrategy | None = None,
        matcher: EmbeddingMatcher | None = None,
    ) -> None:
        self._detector = detector
        self._liveness = liveness
        self._encoder = encoder
        self._matcher = matcher
        self._gallery: tuple[GalleryEntry, ...] = ()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Intercambio dinamico de estrategias
    # ------------------------------------------------------------------
    def set_detector(self, detector: FaceDetectorStrategy) -> None:
        with self._lock:
            self._detector.close()
            self._detector = detector

    def set_liveness(self, liveness: LivenessStrategy) -> None:
        with self._lock:
            self._liveness.close()
            self._liveness = liveness

    def load_gallery(self, gallery: Sequence[GalleryEntry]) -> None:
        """Carga en memoria los embeddings enrolados (evita I/O/frame)."""
        with self._lock:
            self._gallery = tuple(gallery)

    @property
    def detector_name(self) -> str:
        return self._detector.name

    @property
    def liveness_name(self) -> str:
        return self._liveness.name

    # ------------------------------------------------------------------
    # Procesamiento
    # ------------------------------------------------------------------
    def process(self, frame: Frame) -> VisionResult:
        with self._lock:
            detector, liveness = self._detector, self._liveness
            encoder, matcher = self._encoder, self._matcher
            gallery = self._gallery

        faces = detector.detect(frame)
        if not faces:
            liveness.reset()
            return VisionResult(face=None)

        face = faces[0]  # el rostro mas grande = el mas cercano
        liveness_result = liveness.evaluate(frame, face)
        if not liveness_result.is_conclusive or not liveness_result.is_live:
            return VisionResult(face=face, liveness=liveness_result)

        if encoder is None or matcher is None:
            return VisionResult(face=face, liveness=liveness_result)

        try:
            embedding = encoder.encode(frame, face)
        except EncodingError:
            # Sin embedding fiable: nunca se autoriza (minimiza FP).
            return VisionResult(
                face=face,
                liveness=liveness_result,
                match=MatchResult(is_match=False, similarity=0.0),
            )
        match = matcher.match(embedding, gallery)
        return VisionResult(face=face, liveness=liveness_result, match=match)

    def has_face(self, frame: Frame) -> bool:
        """Comprueba rapidamente si hay un rostro en el cuadro."""
        with self._lock:
            detector = self._detector
        return bool(detector.detect(frame))

    def reset_liveness(self) -> None:
        """Reinicia la estrategia de vitalidad tras una decision."""
        with self._lock:
            self._liveness.reset()

    def close(self) -> None:
        self._detector.close()
        self._liveness.close()
        if self._encoder is not None:
            self._encoder.close()
