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
    """Convierte la distancia euclidiana en similitud: 1 / (1 + d).

    Con embeddings L2-normalizados ``d`` esta en [0, 2], por lo que la
    similitud queda en [1/3, 1]; calibre el umbral en consecuencia.
    """

    name = "euclidean"

    def similarity(self, a: Embedding, b: Embedding) -> float:
        va = np.asarray(a, dtype=np.float32).ravel()
        vb = np.asarray(b, dtype=np.float32).ravel()
        if va.shape != vb.shape:
            raise ValueError("Embeddings de dimensiones distintas.")
        distance = float(np.linalg.norm(va - vb))
        return 1.0 / (1.0 + distance)


_METRICS: dict[str, type[SimilarityMetric]] = {
    CosineSimilarity.name: CosineSimilarity,
    EuclideanSimilarity.name: EuclideanSimilarity,
}


def create_metric(name: str) -> SimilarityMetric:
    """Fabrica la metrica por nombre (`cosine` o `euclidean`)."""
    try:
        return _METRICS[name.lower()]()
    except KeyError as exc:
        available = ", ".join(sorted(_METRICS))
        raise ValueError(
            f"Metrica desconocida: '{name}'. Disponibles: {available}"
        ) from exc
