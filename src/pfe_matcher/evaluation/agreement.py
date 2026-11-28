"""Validation humaine des annotations produites par le LLM.

1. `make_validation_sample` tire N jugements de pertinence au hasard (stratifiés
   par CV) dans data/annotations/validation_humaine.csv, SANS la note du LLM.
2. L'humain remplit `relevance_humain` (0/1/2) sans regarder les autres fichiers.
3. `agreement` calcule l'accord brut et le kappa de Cohen pondéré (quadratique)
   entre la note humaine et celle du LLM."""
from __future__ import annotations

import random

import pandas as pd

from .. import config

PATH = config.ANNOTATIONS / "validation_humaine.csv"


def make_validation_sample(n: int = 40, seed: int = 2026) -> str:
    if PATH.exists():
        return f"{PATH} existe déjà (non écrasé)"
    rng = random.Random(seed)
    rows = []
    files = sorted(config.ANNOTATIONS.glob("relevance_*.csv"))
    per = max(1, n // len(files))
    for f in files:
        df = pd.read_csv(f, dtype=str).fillna("")
        df = df[df["relevance"].isin(["0", "1", "2"])]
        for _, r in df.sample(min(per, len(df)), random_state=rng.randint(0, 10**6)).iterrows():
            rows.append({"cv": r["cv"], "subject_id": r["subject_id"], "company": r["company"],
                         "title": r["title"], "description": r["description"], "relevance_humain": ""})
    rng.shuffle(rows)
    pd.DataFrame(rows).to_csv(PATH, index=False, encoding="utf-8-sig")
    return str(PATH)


def cohen_kappa(a: list[int], b: list[int], weights: str | None = "quadratic") -> float:
    cats = [0, 1, 2]
    n = len(a)
    obs = [[0] * 3 for _ in cats]
    for x, y in zip(a, b):
        obs[x][y] += 1
    pa = [sum(obs[i]) / n for i in cats]
    pb = [sum(obs[i][j] for i in cats) / n for j in cats]

    def w(i, j):
        if weights == "quadratic":
            return (i - j) ** 2 / 4
        return 0.0 if i == j else 1.0

    o = sum(w(i, j) * obs[i][j] / n for i in cats for j in cats)
    e = sum(w(i, j) * pa[i] * pb[j] for i in cats for j in cats)
    return 1 - o / e if e else 1.0


def agreement() -> dict | None:
    if not PATH.exists():
        return None
    val = pd.read_csv(PATH, dtype=str).fillna("")
    val = val[val["relevance_humain"].isin(["0", "1", "2"])]
    if val.empty:
        return None
    llm = {}
    for f in config.ANNOTATIONS.glob("relevance_*.csv"):
        df = pd.read_csv(f, dtype=str).fillna("")
        llm.update({(c, s): r for c, s, r in zip(df["cv"], df["subject_id"], df["relevance"])})
    h, m = [], []
    for c, s, r in zip(val["cv"], val["subject_id"], val["relevance_humain"]):
        if (c, s) in llm and llm[(c, s)] in {"0", "1", "2"}:
            h.append(int(r))
            m.append(int(llm[(c, s)]))
    return {"n": len(h), "accord_brut": sum(x == y for x, y in zip(h, m)) / len(h),
            "kappa_pondere": cohen_kappa(h, m), "kappa_simple": cohen_kappa(h, m, weights=None)}
