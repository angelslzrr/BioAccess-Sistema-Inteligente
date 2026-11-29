"""Interfaces abstractas del patron Strategy (OCP + DIP).

El resto del sistema depende SOLO de estas abstracciones. Agregar un
nuevo algoritmo (p. ej. HOG, YuNet) consiste en crear una subclase y
registrarla, sin modificar el pipeline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from src.vision.models import (
    Embedding,
    FaceDetection,
    Frame,
    LivenessResult,
)


class EncodingError(RuntimeError):
    """No se pudo generar el embedding (p. ej. sin landmarks)."""


class FaceDetectorStrategy(ABC):
    """Estrategia de deteccion facial (Haar, HOG, MediaPipe...)."""

    name: ClassVar[str] = "abstract"

    @abstractmethod
    def detect(self, frame: Frame) -> list[FaceDetection]:
        """Devuelve los rostros detectados, del mas grande al menor."""

    def close(self) -> None:
        """Libera recursos nativos (modelos, sesiones)."""


class LivenessStrategy(ABC):
    """Estrategia de deteccion de vitalidad (antispoofing).

    Las estrategias suelen tener estado (p. ej. contar parpadeos a lo
    largo de varios frames); ``reset`` lo reinicia entre personas.
    """

    name: ClassVar[str] = "abstract"

    @abstractmethod
    def evaluate(self, frame: Frame, face: FaceDetection) -> LivenessResult:
        """Evalua la vitalidad del rostro en el frame actual."""

    def reset(self) -> None:
        """Reinicia el estado acumulado."""

    def close(self) -> None:
        """Libera recursos nativos."""


class FaceEncoderStrategy(ABC):
    """Extrae el embedding (vector) de un rostro alineado."""

    name: ClassVar[str] = "abstract"

    @property
    @abstractmethod
    def embedding_size(self) -> int:
        """Dimension del vector generado."""

    @abstractmethod
    def encode(self, frame: Frame, face: FaceDetection) -> Embedding:
        """Normaliza iluminacion, alinea y vectoriza el rostro.

        Lanza :class:`EncodingError` si no es posible alinear el rostro.
        """

    def close(self) -> None:
        """Libera recursos nativos."""


class SimilarityMetric(ABC):
    """Metrica de similitud entre embeddings (coseno, euclidiana...)."""

    name: ClassVar[str] = "abstract"

    @abstractmethod
    def similarity(self, a: Embedding, b: Embedding) -> float:
        """Devuelve un valor en [0, 1]; 1 = identicos."""
