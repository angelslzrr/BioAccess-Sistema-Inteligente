"""Estrategia de deteccion con Haar Cascades (OpenCV, muy ligera)."""

from __future__ import annotations

from typing import Any

from src.vision.interfaces import FaceDetectorStrategy
from src.vision.models import BoundingBox, FaceDetection, Frame
from src.vision.registry import detector_registry


@detector_registry.register("haar")
class HaarCascadeDetector(FaceDetectorStrategy):
    """Detector frontal clasico de Viola-Jones.

    Ventaja: corre a >30 FPS en CPU. Desventaja: sensible a pose y luz,
    por eso se combina con normalizacion de iluminacion (CLAHE).
    """

    name = "haar"

    def __init__(
        self,
        scale_factor: float = 1.1,
        min_neighbors: int = 5,
        min_size: tuple[int, int] = (80, 80),
    ) -> None:
        import cv2  # import diferido: evita cargar OpenCV en pruebas

        self._cv2: Any = cv2
        cascade_path = (
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self._classifier = cv2.CascadeClassifier(cascade_path)
        if self._classifier.empty():
            raise RuntimeError(f"No se pudo cargar {cascade_path}")
        self._scale_factor = scale_factor
        self._min_neighbors = min_neighbors
        self._min_size = min_size

    def detect(self, frame: Frame) -> list[FaceDetection]:
        gray = self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2GRAY)
        gray = self._cv2.equalizeHist(gray)
        boxes = self._classifier.detectMultiScale(
            gray,
            scaleFactor=self._scale_factor,
            minNeighbors=self._min_neighbors,
            minSize=self._min_size,
        )
        detections = [
            FaceDetection(box=BoundingBox(int(x), int(y), int(w), int(h)))
            for (x, y, w, h) in boxes
        ]
        return sorted(detections, key=lambda d: d.box.area, reverse=True)
