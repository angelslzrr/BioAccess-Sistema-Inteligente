"""Estrategia de deteccion con MediaPipe Face Detection (esqueleto)."""

from __future__ import annotations

from src.vision.interfaces import FaceDetectorStrategy
from src.vision.models import FaceDetection, Frame
from src.vision.registry import detector_registry


@detector_registry.register("mediapipe")
class MediaPipeFaceDetector(FaceDetectorStrategy):
    """Detector BlazeFace de MediaPipe: robusto a pose, apto para CPU.

    TODO(iteracion-2):
        * Instanciar ``mediapipe.solutions.face_detection.FaceDetection``
          (``model_selection=0`` para distancias < 2 m).
        * Convertir BGR -> RGB y mapear ``relative_bounding_box`` a
          :class:`~src.vision.models.BoundingBox` en pixeles.
        * Exponer los 6 keypoints como ``landmarks`` para la alineacion.
    """

    name = "mediapipe"

    def __init__(self, min_confidence: float = 0.6) -> None:
        self._min_confidence = min_confidence

    def detect(self, frame: Frame) -> list[FaceDetection]:
        raise NotImplementedError(
            "MediaPipeFaceDetector se implementara en la iteracion 2."
        )
