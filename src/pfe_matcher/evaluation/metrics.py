"""Métriques d'évaluation.

Classement : pertinence graduée 0 (non pertinent), 1 (partiellement), 2 (très pertinent).
- Precision@K / Recall@K : un sujet est « pertinent » si note >= `threshold` (défaut 1).
- nDCG@K : gain gradué 2^note - 1.
Les sujets non annotés dans le top-K comptent comme non pertinents ; la
couverture d'annotation (judged@K) est rapportée pour juger la fiabilité.

Extraction : précision / rappel / F1 (micro et macro) entre ensembles de compétences."""
from __future__ import annotations

import math


def precision_at_k(ranked: list[str], rel: dict[str, int], k: int, threshold: int = 1) -> float:
    top = ranked[:k]
    return sum(rel.get(i, 0) >= threshold for i in top) / k if k else 0.0


def recall_at_k(ranked: list[str], rel: dict[str, int], k: int, threshold: int = 1) -> float:
    n_rel = sum(v >= threshold for v in rel.values())
    if n_rel == 0:
        return float("nan")
    return sum(rel.get(i, 0) >= threshold for i in ranked[:k]) / n_rel


def dcg(gains: list[float]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked: list[str], rel: dict[str, int], k: int) -> float:
    gains = [2 ** rel.get(i, 0) - 1 for i in ranked[:k]]
    ideal = sorted((2 ** v - 1 for v in rel.values()), reverse=True)[:k]
    idcg = dcg(ideal)
    return dcg(gains) / idcg if idcg > 0 else float("nan")


def average_precision(ranked: list[str], rel: dict[str, int], threshold: int = 1) -> float:
    n_rel = sum(v >= threshold for v in rel.values())
    if n_rel == 0:
        return float("nan")
    hits, s = 0, 0.0
    for i, sid in enumerate(ranked, start=1):
        if rel.get(sid, 0) >= threshold:
            hits += 1
            s += hits / i
    return s / n_rel


def judged_at_k(ranked: list[str], rel: dict[str, int], k: int) -> float:
    return sum(i in rel for i in ranked[:k]) / k


def set_prf(pred: set[str], gold: set[str]) -> tuple[int, int, int]:
    tp = len(pred & gold)
    return tp, len(pred - gold), len(gold - pred)


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f}


def extraction_scores(pairs: list[tuple[set[str], set[str]]]) -> dict[str, dict[str, float]]:
    """pairs = [(prédit, référence), ...] -> scores micro et macro."""
    TP = FP = FN = 0
    macro = []
    for pred, gold in pairs:
        tp, fp, fn = set_prf(pred, gold)
        TP, FP, FN = TP + tp, FP + fp, FN + fn
        macro.append(prf(tp, fp, fn))
    m = {k: sum(x[k] for x in macro) / len(macro) for k in ("precision", "recall", "f1")} if macro else {}
    return {"micro": prf(TP, FP, FN), "macro": m}
