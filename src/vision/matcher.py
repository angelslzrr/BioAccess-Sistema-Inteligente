"""Comparacion 1:N de un embedding contra la galeria enrolada."""

from __future__ import annotations

from collections.abc import Sequence

from src.vision.interfaces import SimilarityMetric
from src.vision.models import Embedding, GalleryEntry, MatchResult
from src.vision.similarity import CosineSimilarity


class EmbeddingMatcher:
    """Busca la identidad mas parecida y aplica el umbral de decision.

    Trade-off del SPEC: minimizar Falsos Positivos -> el umbral debe ser
    exigente (se calibrara con el Golden Dataset).
    """

    def __init__(
        self,
        threshold: float,
        metric: SimilarityMetric | None = None,
        min_margin: float = 0.0,
    ) -> None:
        """``min_margin``: ventaja minima sobre el 2.o usuario mas cercano.

        Con ``0.0`` (por defecto) solo se aplica el umbral absoluto.
        """
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("El umbral debe estar en [0, 1].")
        if min_margin < 0.0:
            raise ValueError("El margen no puede ser negativo.")
        self._threshold = threshold
        self._min_margin = min_margin
        self._metric = metric or CosineSimilarity()

    @property
    def threshold(self) -> float:
        return self._threshold

    def match(
        self,
        probe: Embedding,
        gallery: Sequence[GalleryEntry],
    ) -> MatchResult:
        best: GalleryEntry | None = None
        best_score = 0.0
        runner_up = 0.0  # mejor puntaje de OTRO usuario
        for entry in gallery:
            score = self._metric.similarity(probe, entry.embedding)
            if score > best_score:
                if best is not None and best.user_id != entry.user_id:
                    runner_up = best_score
                best, best_score = entry, score
            elif best is not None and entry.user_id != best.user_id:
                runner_up = max(runner_up, score)

        if best is None or best_score < self._threshold:
            return MatchResult(is_match=False, similarity=best_score)
        if best_score - runner_up < self._min_margin:
            return MatchResult(is_match=False, similarity=best_score)
        return MatchResult(
            is_match=True,
            similarity=best_score,
            user_id=best.user_id,
            full_name=best.full_name,
        )
