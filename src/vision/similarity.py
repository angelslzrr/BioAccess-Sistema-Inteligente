"""Metricas de similitud entre embeddings (NumPy puro, CPU)."""

from __future__ import annotations

import numpy as np

from src.vision.interfaces import SimilarityMetric
from src.vision.models import Embedding

_EPSILON: float = 1e-10


class CosineSimilarity(SimilarityMetric):
    """Similitud coseno re-escalada de [-1, 1] a [0, 1]."""

    name = "cosine"

    def similarity(self, a: Embedding, b: Embedding) -> float:
        va = np.asarray(a, dtype=np.float32).ravel()
        vb = np.asarray(b, dtype=np.float32).ravel()
        if va.shape != vb.shape:
            raise ValueError("Embeddings de dimensiones distintas.")
        denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
        cosine = float(np.dot(va, vb)) / max(denom, _EPSILON)
        return float(np.clip((cosine + 1.0) / 2.0, 0.0, 1.0))


class EuclideanSimilarity(SimilarityMetric):
    """Convierte la distancia euclidiana en similitud: 1 / (1 + d)."""

    name = "euclidean"

    def similarity(self, a: Embedding, b: Embedding) -> float:
        va = np.asarray(a, dtype=np.float32).ravel()
        vb = np.asarray(b, dtype=np.float32).ravel()
        if va.shape != vb.shape:
            raise ValueError("Embeddings de dimensiones distintas.")
        distance = float(np.linalg.norm(va - vb))
        return 1.0 / (1.0 + distance)
