"""Objetos de valor (inmutables) del dominio de vision."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeAlias

import numpy as np
import numpy.typing as npt

Frame: TypeAlias = npt.NDArray[np.uint8]
"""Imagen BGR (formato OpenCV) de forma ``(alto, ancho, 3)``."""

Embedding: TypeAlias = npt.NDArray[np.float32]
"""Vector de caracteristicas faciales de dimension fija."""

Point: TypeAlias = tuple[float, float]


@dataclass(frozen=True, slots=True)
class BoundingBox:
    x: int
    y: int
    width: int
    height: int

    @property
    def area(self) -> int:
        return self.width * self.height

    def crop(self, frame: Frame) -> Frame:
        """Recorta la region del rostro respetando los bordes."""
        h, w = frame.shape[:2]
        x0, y0 = max(self.x, 0), max(self.y, 0)
        x1 = min(self.x + self.width, w)
        y1 = min(self.y + self.height, h)
        return frame[y0:y1, x0:x1]


@dataclass(frozen=True, slots=True)
class FaceDetection:
    box: BoundingBox
    confidence: float = 1.0
    landmarks: tuple[Point, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class LivenessResult:
    is_live: bool
    score: float
    strategy: str
    reason: str | None = None
    is_conclusive: bool = True
    """``False`` mientras la estrategia necesita mas frames."""


@dataclass(frozen=True, slots=True)
class MatchResult:
    is_match: bool
    similarity: float
    user_id: str | None = None
    full_name: str | None = None


@dataclass(frozen=True, slots=True)
class GalleryEntry:
    """Embedding enrolado asociado a un usuario."""

    user_id: str
    full_name: str
    embedding: Embedding


@dataclass(frozen=True, slots=True)
class VisionResult:
    """Salida agregada del pipeline para un frame."""

    face: FaceDetection | None
    liveness: LivenessResult | None = None
    match: MatchResult | None = None

    @property
    def has_face(self) -> bool:
        return self.face is not None
