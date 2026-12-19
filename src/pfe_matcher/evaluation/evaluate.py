"""Évaluation comparative des approches de matching et de l'extraction de compétences."""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from ..cv_parser import CVProfile, parse_cv
from ..matching.profession import factors
from ..matching.rankers import HybridRanker, make_ranker
from ..schema import Subject
from ..skills import get_extractor
from .annotation import load_relevance
from .metrics import (average_precision, extraction_scores, judged_at_k, ndcg_at_k,
                      precision_at_k, recall_at_k)

KS = (5, 10)
METHODS = ("exact", "tfidf", "embedding", "hybrid")


def find_cv(name: str) -> Path | None:
    for p in config.RAW_CVS.rglob("*"):
        if p.is_file() and p.stem == name:
            return p
    return None


def ranking_metrics(ranked: list[str], rel: dict[str, int]) -> dict[str, float]:
    m = {}
    for k in KS:
        m[f"P@{k}"] = precision_at_k(ranked, rel, k)
        m[f"R@{k}"] = recall_at_k(ranked, rel, k)
        m[f"nDCG@{k}"] = ndcg_at_k(ranked, rel, k)
        m[f"P2@{k}"] = precision_at_k(ranked, rel, k, threshold=2)  # strict : seulement les « 2 »
        m[f"judged@{k}"] = judged_at_k(ranked, rel, k)
    m["MAP"] = average_precision(ranked, rel)
    m["MAP2"] = average_precision(ranked, rel, threshold=2)
    return m


def load_annotated_cvs() -> list[tuple[CVProfile, dict[str, int]]]:
    out = []
    for f in sorted(config.ANNOTATIONS.glob("relevance_*.csv")):
        rel = load_relevance(f)
        name = f.stem.removeprefix("relevance_")
        cv_path = find_cv(name)
        if rel and cv_path:
            out.append((parse_cv(cv_path), rel))
    return out


def load_lots(subjects: list[Subject]) -> list[list[int]]:
    """Lots de 300 sujets tirés au hasard, figés : ils imitent les nouveautés d'une collecte, un
    cas plus difficile que le corpus entier (où le top 10 est presque toujours pertinent)."""
    path = config.ANNOTATIONS / "lots.json"
    if not path.exists():
        return []
    pos = {s.id: i for i, s in enumerate(subjects)}
    return [[pos[i] for i in lot if i in pos] for lot in json.loads(path.read_text(encoding="utf-8"))]


def tune_hybrid(scores_by_cv, rels, subjects) -> dict[str, float]:
    """Grille de poids, choisie par nDCG@10 moyen (à valider en leave-one-CV-out)."""
    best, best_w = -1, None
    grid = [x / 10 for x in range(0, 11)]
    for we, wt in itertools.product(grid, grid):
        wm = round(1 - we - wt, 2)
        if wm < 0:
            continue
        w = {"exact": we, "tfidf": wt, "embedding": wm}
        vals = []
        for comps, rel in zip(scores_by_cv, rels):
            sc = HybridRanker(w).combine({k: v for k, v in comps.items() if w[k] > 0})
            ranked = [subjects[i].id for i in np.argsort(-sc, kind="stable")]
            v = ndcg_at_k(ranked, rel, 10)
            if not math.isnan(v):
                vals.append(v)
        if vals and np.mean(vals) > best:
            best, best_w = float(np.mean(vals)), w
    return best_w or {"exact": 0.4, "tfidf": 0.15, "embedding": 0.45}


def evaluate_ranking(subjects: list[Subject]) -> tuple[pd.DataFrame, dict]:
    data = load_annotated_cvs()
    if not data:
        return pd.DataFrame(), {}
    base = {m: make_ranker(m).fit(subjects) for m in ("exact", "tfidf", "embedding")}
    comps_by_cv = [{m: r.score(cv) for m, r in base.items()} for cv, _ in data]
    active = {s.id for s in subjects}  # les notes de sujets retirés du corpus ne comptent plus
    data = [(cv, {i: r for i, r in rel.items() if i in active}) for cv, rel in data]
    rels = [rel for _, rel in data]
    factors_by_cv = [np.array(factors(cv, subjects)) for cv, _ in data]
    rows, lot_rows = [], []
    lots = load_lots(subjects)
    for (cv, rel), comps, fac in zip(data, comps_by_cv, factors_by_cv):
        h = HybridRanker().combine(comps)
        for m, sc in {**comps, "hybrid (sans règle métier)": h, "hybrid (poids défaut)": h * fac}.items():
            # hybrides seulement : les notes des lots couvrent leur top 10, pas celui des méthodes seules
            for n, lot in enumerate(lots if m.startswith("hybrid") else []):
                ranked = [subjects[i].id for i in sorted(lot, key=lambda i: -sc[i])]
                in_lot = {i: rel[i] for i in ranked if i in rel}
                lot_rows.append({"cv": cv.name, "lot": n, "method": m, **ranking_metrics(ranked, in_lot)})
        for m, sc in comps.items():
            ranked = [subjects[i].id for i in np.argsort(-sc, kind="stable")]
            rows.append({"cv": cv.name, "method": m, **ranking_metrics(ranked, rel)})
        ranked = [subjects[i].id for i in np.argsort(-h * fac, kind="stable")]
        rows.append({"cv": cv.name, "method": "hybrid (poids défaut)", **ranking_metrics(ranked, rel)})

    info = {}
    if len(data) >= 2:  # leave-one-CV-out : poids appris sur les autres CVs
        for j, ((cv, rel), comps) in enumerate(zip(data, comps_by_cv)):
            w = tune_hybrid([c for i, c in enumerate(comps_by_cv) if i != j],
                            [r for i, r in enumerate(rels) if i != j], subjects)
            sc = HybridRanker(w).combine({k: v for k, v in comps.items() if w[k] > 0}) * factors_by_cv[j]
            ranked = [subjects[i].id for i in np.argsort(-sc, kind="stable")]
            rows.append({"cv": cv.name, "method": "hybrid (poids appris, LOO)", **ranking_metrics(ranked, rel)})
        info["tuned_weights_all"] = tune_hybrid(comps_by_cv, rels, subjects)
    info["n_cvs"] = len(data)
    info["lots"] = pd.DataFrame(lot_rows)
    info["n_judgments"] = sum(len(r) for r in rels)
    return pd.DataFrame(rows), info


def evaluate_extraction(subjects: list[Subject]) -> dict | None:
    path = config.ANNOTATIONS / "extraction_gold.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, dtype=str).fillna("")
    df = df[df["gold_skills"].str.strip() != ""]
    if df.empty:
        return None
    ext = get_extractor()
    by_id = {s.id: s for s in subjects}
    pairs_explicit, pairs_all = [], []
    for sid, gold in zip(df["subject_id"], df["gold_skills"]):
        s = by_id.get(sid)
        if not s:
            continue
        g = {x.strip() for x in gold.split(";") if x.strip()}
        pairs_explicit.append((set(ext.extract_list(s.skill_text(), with_implied=False)), g))
        pairs_all.append((set(s.skills), g))
    return {"n_subjects": len(pairs_all),
            "sans compétences implicites": extraction_scores(pairs_explicit),
            "avec compétences implicites": extraction_scores(pairs_all)}


def write_report(df: pd.DataFrame, info: dict, extraction: dict | None,
                 fields: dict | None = None, skills_cmp: dict | None = None,
                 dedup: dict | None = None) -> Path:
    config.RESULTS.mkdir(exist_ok=True)
    lines = ["# Résultats expérimentaux\n"]
    if not df.empty:
        df.to_csv(config.RESULTS / "ranking_metrics_per_cv.csv", index=False)
        cols = [c for c in df.columns if c not in ("cv", "method")]
        mean = df.groupby("method", sort=False)[cols].mean(numeric_only=True).round(3)
        mean.to_csv(config.RESULTS / "ranking_metrics.csv")
        lines += [f"## Classement ({info['n_cvs']} CV, {info['n_judgments']} jugements)\n",
                  "P@K, R@K, MAP : pertinent = note ≥ 1. P2@K, MAP2 : pertinent = note 2 (strict). "
                  "nDCG gradué. Les sujets non annotés comptent comme non pertinents (voir judged@K).\n",
                  mean.to_markdown(), ""]
        if len(info.get("lots", ())):
            lots = info["lots"]
            lots.to_csv(config.RESULTS / "ranking_metrics_lots.csv", index=False)
            lot_mean = lots.groupby("method", sort=False)[["nDCG@10", "P@10", "P2@10", "judged@10"]].mean().round(3)
            lines += ["### Lots de 300 sujets (nouveautés simulées d'une collecte)\n", lot_mean.to_markdown(), ""]
        if "tuned_weights_all" in info:
            lines.append(f"Poids hybrides appris sur tous les CV : `{info['tuned_weights_all']}`\n")
    else:
        lines.append("_Aucune annotation de pertinence remplie (data/annotations/relevance_*.csv)._\n")
    if extraction:
        lines.append(f"## Extraction de compétences ({extraction['n_subjects']} sujets annotés)\n")
        for variant in ("sans compétences implicites", "avec compétences implicites"):
            e = extraction[variant]
            lines.append(f"- **{variant}** — micro P/R/F1 = "
                         f"{e['micro']['precision']:.3f} / {e['micro']['recall']:.3f} / {e['micro']['f1']:.3f} ; "
                         f"macro F1 = {e['macro']['f1']:.3f}")
    else:
        lines.append("\n_Aucune annotation d'extraction remplie (data/annotations/extraction_gold.csv)._")
    if skills_cmp:
        lines += ["", f"## Compétences : dictionnaire seul vs dictionnaire + NLP ({skills_cmp['n']} sujets)\n",
                  "P/R/F1 micro sur les compétences de la taxonomie (sans compétences implicites) ; "
                  "« hors taxonomie » = termes techniques trouvés en plus, non mesurables par la référence.\n",
                  "| Méthode | Précision | Rappel | F1 | Hors taxonomie (occurrences) | Précision hors taxo. | "
                  "Couverture hors taxo. |", "|---|---|---|---|---|---|---|"]
        for m, v in skills_cmp["methods"].items():
            ph, ch = v.get("precision_hors_taxo"), v.get("couverture_hors_taxo")
            lines.append(f"| {m} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | {v['hors_taxonomie']} | "
                         f"{'' if ph is None else f'{ph:.2f}'} | {'' if ch is None else f'{ch:.2f}'} |")
        lines += ["", "Sensibilité au seuil de liaison τ (dict+emb) :", "",
                  "| τ | Précision | Rappel | F1 |", "|---|---|---|---|"]
        for t, v in skills_cmp["sensitivity_tau"].items():
            lines.append(f"| {t:.2f} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} |")
        pd.DataFrame([{"methode": m, "sujet": t, "terme": e} for m, ex in skills_cmp["extras"].items()
                      for t, e in ex]).to_csv(config.RESULTS / "skills_extra_terms.csv", index=False,
                                              encoding="utf-8-sig")
    if fields:
        lines += ["", f"## Extraction des champs ({fields['_n']} sujets, référence = texte brut des pages)\n",
                  "| Champ | Précision | Rappel | F1 | VP | FP | FN |", "|---|---|---|---|---|---|---|"]
        for name, v in fields.items():
            if not name.startswith("_"):
                lines.append(f"| {name} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | "
                             f"{v['tp']} | {v['fp']} | {v['fn']} |")
    if dedup:
        lines += ["", f"## Dédoublonnage ({dedup['n_pairs']} paires annotées)\n",
                  "Précision = part des paires fusionnées qui sont réellement le même sujet "
                  "(échantillon stratifié par règle, tiré avant la correction de la règle "
                  "« titre+description »).\n",
                  "| Règle | Paires jugées | Précision | Fusions dans le corpus |", "|---|---|---|---|"]
        pop = dedup.get("population", {})
        for r, v in dedup["per_reason"].items():
            lines.append(f"| {r} | {v['n']} | {v['precision']:.2f} | {pop.get(r, '')} |")
        lines.append(f"\nPrécision globale (échantillon) : {dedup['precision']:.2f}. Paires juste sous le "
                     f"seuil sémantique : {dedup['near_dup_rate']:.0%} de doublons manqués sur "
                     f"{dedup['near_n']} jugées.")
        if dedup.get("recall_est") is not None:
            lines.append(f"Rappel estimé (borne haute : les doublons manqués hors de cette bande ne sont "
                         f"pas comptés) : {dedup['recall_est']:.2f}.")
    path = config.RESULTS / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
