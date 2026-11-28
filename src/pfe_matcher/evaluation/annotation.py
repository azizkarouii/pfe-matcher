"""Génération des fichiers d'annotation (à remplir à la main, dans Excel par ex.).

1. Pertinence (classement) : pour chaque CV, un « pool » = union du top-N de
   chaque méthode + quelques sujets tirés au hasard, mélangé pour ne pas révéler
   quelle méthode a proposé quoi (évite le biais d'annotation). Colonne à remplir :
   `relevance` = 0 / 1 / 2.
2. Extraction : échantillon stratifié de sujets ; colonne `gold_skills` à remplir
   (compétences séparées par « ; », noms de la taxonomie). Les prédictions ne sont
   volontairement PAS affichées pour ne pas influencer l'annotateur."""
from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

from .. import config
from ..cv_parser import CVProfile
from ..matching import make_ranker
from ..schema import Subject


def relevance_path(cv_name: str) -> Path:
    return config.ANNOTATIONS / f"relevance_{cv_name}.csv"


def build_relevance_pool(cv: CVProfile, subjects: list[Subject], methods=("exact", "tfidf", "embedding"),
                         depth: int = 15, n_random: int = 10, seed: int = 42, rankers=None) -> Path:
    pool: set[int] = set()
    for m in methods:
        r = (rankers or {}).get(m) or make_ranker(m).fit(subjects)
        scores = r.score(cv)
        pool.update(sorted(range(len(subjects)), key=lambda i: -scores[i])[:depth])
    rng = random.Random(seed)
    rest = [i for i in range(len(subjects)) if i not in pool]
    pool.update(rng.sample(rest, min(n_random, len(rest))))
    idx = list(pool)
    rng.shuffle(idx)

    rows = [{
        "cv": cv.name, "subject_id": subjects[i].id, "company": subjects[i].company,
        "title": subjects[i].title, "domain": subjects[i].domain,
        "skills": "; ".join(subjects[i].skills),
        "description": (subjects[i].description or "")[:400].replace("\n", " "),
        "relevance": "", "notes": "",
    } for i in idx]
    df = pd.DataFrame(rows)
    path = relevance_path(cv.name)
    if path.exists():  # conserve les annotations déjà faites
        old = pd.read_csv(path, dtype=str).fillna("")
        keep = old[old["relevance"].str.strip() != ""][["subject_id", "relevance", "notes"]]
        df = df.drop(columns=["relevance", "notes"]).merge(keep, on="subject_id", how="left").fillna("")
        # les lignes annotées qui ne sont plus dans le pool sont gardées aussi
        extra = old[~old["subject_id"].isin(df["subject_id"])]
        df = pd.concat([df, extra], ignore_index=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return path


def build_extraction_template(subjects: list[Subject], n: int = 40, seed: int = 7) -> Path:
    path = config.ANNOTATIONS / "extraction_gold.csv"
    if path.exists():
        return path  # ne jamais écraser un fichier potentiellement annoté
    rng = random.Random(seed)
    by_src: dict[str, list[Subject]] = {}
    for s in subjects:
        if s.extraction_method != "ocr":  # les sujets OCR n'ont qu'un titre
            by_src.setdefault(s.source_file, []).append(s)
    total = sum(len(v) for v in by_src.values())
    sample: list[Subject] = []
    for src, lst in by_src.items():
        k = max(2, round(n * len(lst) / total))
        sample += rng.sample(lst, min(k, len(lst)))
    rows = [{"subject_id": s.id, "company": s.company, "title": s.title,
             "text": s.full_text().replace("\n", " ")[:1500], "gold_skills": ""} for s in sample]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")
    return path


def load_relevance(path: Path) -> dict[str, int]:
    df = pd.read_csv(path, dtype=str).fillna("")
    out = {}
    for sid, rel in zip(df["subject_id"], df["relevance"]):
        rel = rel.strip()
        if rel in {"0", "1", "2"}:
            out[sid] = int(rel)
    return out
