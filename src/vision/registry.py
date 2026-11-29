"""Registro de estrategias (Factory + OCP).

Las implementaciones se auto-registran con un decorador; el pipeline
las crea por nombre a partir de ``FACE_DETECTOR`` / ``LIVENESS_STRATEGY``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Generic, TypeVar

from src.vision.interfaces import (
    FaceDetectorStrategy,
    FaceEncoderStrategy,
    LivenessStrategy,
)

T = TypeVar("T")


class StrategyRegistry(Generic[T]):
    """Mapa ``nombre -> clase`` para un tipo de estrategia."""

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self._items: dict[str, type[T]] = {}

    def register(self, name: str) -> Callable[[type[T]], type[T]]:
        def decorator(cls: type[T]) -> type[T]:
            key = name.lower()
            if key in self._items:
                raise ValueError(f"{self._kind} '{name}' ya registrado.")
            self._items[key] = cls
            return cls

        return decorator

    def create(self, name: str, **kwargs: Any) -> T:
        try:
            cls = self._items[name.lower()]
        except KeyError as exc:
            available = ", ".join(sorted(self._items)) or "ninguno"
            raise ValueError(
                f"{self._kind} desconocido: '{name}'. "
                f"Disponibles: {available}"
            ) from exc
        return cls(**kwargs)

    @property
    def available(self) -> tuple[str, ...]:
        return tuple(sorted(self._items))


detector_registry: StrategyRegistry[FaceDetectorStrategy] = (
    StrategyRegistry("Detector facial")
)
liveness_registry: StrategyRegistry[LivenessStrategy] = (
    StrategyRegistry("Estrategia de vitalidad")
)
encoder_registry: StrategyRegistry[FaceEncoderStrategy] = (
    StrategyRegistry("Encoder facial")
)


def load_builtin_strategies() -> None:
    """Importa los modulos concretos para que se auto-registren."""
    from src.vision import detectors, encoders, liveness  # noqa: F401
