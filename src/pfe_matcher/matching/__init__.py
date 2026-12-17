"""Point d'entrée haut niveau : recommander des sujets pour un CV."""
from __future__ import annotations

import numpy as np

from ..cv_parser import CVProfile
from ..schema import Subject
from .explain import explain
from .rankers import RANKERS, EmbeddingRanker, HybridRanker, Ranker, make_ranker

__all__ = ["recommend", "make_ranker", "RANKERS", "explain"]

_FITTED: dict[tuple, Ranker] = {}


def get_fitted(method: str, subjects: list[Subject]) -> Ranker:
    key = (method, tuple(s.content_hash for s in subjects))
    if key not in _FITTED:
        if len(_FITTED) > 8:
            _FITTED.clear()
        _FITTED[key] = make_ranker(method).fit(subjects)
    return _FITTED[key]


def recommend(cv: CVProfile, subjects: list[Subject], method: str = "hybrid",
              top_k: int | None = 20, only: set[str] | None = None) -> list[dict]:
    """`only` : ne classer que ces sujets (ids). Les scores restent calculés sur tout `subjects`,
    donc comparables à ceux d'une recommandation normale."""
    ranker = get_fitted(method, subjects)
    scores = ranker.score(cv)
    order = np.argsort(-scores, kind="stable")
    if only is not None:
        order = [i for i in order if subjects[i].id in only]
    if top_k:
        order = order[:top_k]

    emb = ranker if isinstance(ranker, EmbeddingRanker) else (
        ranker.parts["embedding"] if isinstance(ranker, HybridRanker) and ranker.weights.get("embedding") else None)
    comps = getattr(ranker, "last_components", None)

    results = []
    for rank, i in enumerate(order, start=1):
        s = subjects[i]
        evidence = None
        if emb is not None and getattr(emb, "evidence", None):
            j, sim = emb.evidence[i]
            evidence = {"passage": emb.cv_chunks[j], "similarity": round(sim, 3)}
        item = {
            "rank": rank,
            "score": round(float(scores[i]), 4),
            "subject": s.to_dict(),
            "explanation": explain(cv, s, evidence),
        }
        if comps:
            item["components"] = {n: round(float(v[i]), 4) for n, v in comps.items()}
        results.append(item)
    return results
