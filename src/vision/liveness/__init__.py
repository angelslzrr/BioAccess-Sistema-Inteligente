"""Estrategias de vitalidad / antispoofing (se auto-registran)."""

from src.vision.liveness.blink import BlinkLivenessStrategy, eye_aspect_ratio
from src.vision.liveness.three_fingers import ThreeFingerGestureStrategy

__all__ = [
    "BlinkLivenessStrategy",
    "ThreeFingerGestureStrategy",
    "eye_aspect_ratio",
]
