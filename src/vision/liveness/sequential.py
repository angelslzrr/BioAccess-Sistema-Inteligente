"""Vitalidad escalonada: parpadeo y, ante ambiguedad, gesto de 3 dedos."""

from __future__ import annotations

from src.vision.interfaces import LivenessStrategy
from src.vision.liveness.blink import BlinkLivenessStrategy
from src.vision.liveness.three_fingers import ThreeFingerGestureStrategy
from src.vision.models import FaceDetection, Frame, LivenessResult
from src.vision.registry import liveness_registry


@liveness_registry.register("blink_then_fingers")
class BlinkThenFingersStrategy(LivenessStrategy):
    """Primero exige parpadeo (EAR); si no hay parpadeo es ambiguo.

    Un resultado ambiguo (poca luz, lentes, ojos poco visibles) escala al
    desafio de 3 dedos. Si ese tambien falla, se declara suplantacion.
    """

    name = "blink_then_fingers"

    def __init__(
        self,
        primary: LivenessStrategy | None = None,
        fallback: LivenessStrategy | None = None,
    ) -> None:
        self._primary = primary or BlinkLivenessStrategy(timeout_s=4.0)
        self._fallback = fallback or ThreeFingerGestureStrategy()
        self._escalated = False

    def evaluate(self, frame: Frame, face: FaceDetection) -> LivenessResult:
        if self._escalated:
            fallback = self._fallback.evaluate(frame, face)
            if fallback.is_conclusive and not fallback.is_live:
                return LivenessResult(
                    is_live=False,
                    score=fallback.score,
                    strategy=self.name,
                    reason="Posible suplantación (falló prueba de vida)",
                    is_conclusive=True,
                )
            return fallback
        result = self._primary.evaluate(frame, face)
        if result.is_conclusive and not result.is_live:
            self._escalated = True
            return LivenessResult(
                is_live=False,
                score=result.score,
                strategy=self.name,
                reason="Muestre 3 dedos",
                is_conclusive=False,
            )
        return result

    def reset(self) -> None:
        self._escalated = False
        self._primary.reset()
        self._fallback.reset()

    def close(self) -> None:
        self._primary.close()
        self._fallback.close()
