"""Capa de vision: estrategias intercambiables de deteccion y vitalidad."""

from src.vision.interfaces import (
    FaceDetectorStrategy,
    FaceEncoderStrategy,
    LivenessStrategy,
    SimilarityMetric,
)
from src.vision.models import (
    BoundingBox,
    FaceDetection,
    LivenessResult,
    MatchResult,
    VisionResult,
)
from src.vision.pipeline import VisionPipeline
from src.vision.registry import detector_registry, liveness_registry

__all__ = [
    "BoundingBox",
    "FaceDetection",
    "FaceDetectorStrategy",
    "FaceEncoderStrategy",
    "LivenessResult",
    "LivenessStrategy",
    "MatchResult",
    "SimilarityMetric",
    "VisionPipeline",
    "VisionResult",
    "detector_registry",
    "liveness_registry",
]
