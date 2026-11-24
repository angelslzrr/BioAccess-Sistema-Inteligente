"""Detectores faciales concretos (se auto-registran al importarse)."""

from src.vision.detectors.haar_cascade import HaarCascadeDetector
from src.vision.detectors.mediapipe_detector import MediaPipeFaceDetector

__all__ = ["HaarCascadeDetector", "MediaPipeFaceDetector"]
