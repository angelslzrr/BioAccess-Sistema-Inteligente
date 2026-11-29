"""Estrategias de vitalidad / antispoofing (se auto-registran)."""

from src.vision.liveness.blink import BlinkLivenessStrategy, eye_aspect_ratio
from src.vision.liveness.sequential import BlinkThenFingersStrategy
from src.vision.liveness.three_fingers import (
    ThreeFingerGestureStrategy,
    count_extended_fingers,
)

__all__ = [
    "BlinkLivenessStrategy",
    "BlinkThenFingersStrategy",
    "ThreeFingerGestureStrategy",
    "count_extended_fingers",
    "eye_aspect_ratio",
]
