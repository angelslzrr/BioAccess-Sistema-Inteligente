"""Estrategia de deteccion con MediaPipe Face Detector (BlazeFace)."""

from __future__ import annotations

from pathlib import Path

from src.vision.interfaces import FaceDetectorStrategy
from src.vision.mediapipe_runtime import (
    FACE_DETECTOR_MODEL,
    model_path,
    to_mp_image,
)
from src.vision.models import BoundingBox, FaceDetection, Frame
from src.vision.registry import detector_registry


@detector_registry.register("mediapipe")
class MediaPipeFaceDetector(FaceDetectorStrategy):
    """Detector BlazeFace (short range): robusto a pose, apto para CPU.

    Devuelve ademas los 6 keypoints de BlazeFace en pixeles
    (ojos, nariz, boca y oidos) en ``FaceDetection.landmarks``.
    """

    name = "mediapipe"

    def __init__(
        self,
        min_confidence: float = 0.6,
        models_dir: str | Path | None = None,
    ) -> None:
        try:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except ImportError as exc:
            raise RuntimeError(
                "MediaPipe no esta instalado. Use FACE_DETECTOR=haar o "
                "instale: pip install mediapipe"
            ) from exc

        options = vision.FaceDetectorOptions(
            base_options=mp_python.BaseOptions(
                model_asset_path=model_path(FACE_DETECTOR_MODEL, models_dir)
            ),
            min_detection_confidence=min_confidence,
        )
        self._detector = vision.FaceDetector.create_from_options(options)

    def detect(self, frame: Frame) -> list[FaceDetection]:
        result = self._detector.detect(to_mp_image(frame))
        height, width = frame.shape[:2]
        detections: list[FaceDetection] = []
        for item in result.detections:
            bbox = item.bounding_box
            box = BoundingBox(
                x=max(int(bbox.origin_x), 0),
                y=max(int(bbox.origin_y), 0),
                width=int(bbox.width),
                height=int(bbox.height),
            )
            score = item.categories[0].score if item.categories else 1.0
            keypoints = tuple(
                (float(k.x * width), float(k.y * height))
                for k in item.keypoints
            )
            detections.append(
                FaceDetection(
                    box=box,
                    confidence=float(score),
                    landmarks=keypoints,
                )
            )
        return sorted(detections, key=lambda d: d.box.area, reverse=True)

    def close(self) -> None:
        self._detector.close()
