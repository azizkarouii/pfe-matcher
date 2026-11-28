"""Évaluation de l'extraction des champs (titre, entreprise, durée, localisation) sur
data/annotations/fields_gold.csv (référence établie à partir du texte brut des pages).

Règles de correspondance (fixées à l'avance) :
- titre : similarité floue (token_set_ratio) >= 90 avec l'un des titres de la page
  (« || » sépare plusieurs sujets d'une même page ; « ∅ » = la page n'est pas un sujet) ;
- entreprise : noms normalisés égaux ou similarité >= 90 ;
- durée : mêmes nombres de mois / semaines (« 4 to 6 months » = « 4/6 mois ») ;
- localisation : mêmes lieux (pays « Tunisie » et modes télétravail/hybride ignorés).
Par champ : VP = prédiction non vide et correcte ; FP = prédiction non vide incorrecte ;
FN = référence non vide sans prédiction correcte."""
from __future__ import annotations

import re

import pandas as pd
from rapidfuzz import fuzz

from .. import config
from ..text_utils import normalize

NOISE_LOC = {"tunisie", "tunisia", "tn", "hybride", "hybrid", "teletravail", "remote", "remotely", "on-site", "site"}


def _title_ok(pred: str, gold: str) -> bool:
    golds = [g.strip() for g in gold.split("||") if g.strip()]
    return any(fuzz.token_set_ratio(normalize(pred), normalize(g)) >= 90 for g in golds)


def _company_ok(pred: str, gold: str) -> bool:
    return normalize(pred) == normalize(gold) or fuzz.token_set_ratio(normalize(pred), normalize(gold)) >= 90


def _nums(s: str) -> set[str]:
    return set(re.findall(r"\d+", s or ""))


def _places(s: str) -> set[str]:
    toks = {t.strip(" ()[]") for t in re.split(r"[,/;]|\s-\s|\s–\s", normalize(s)) if t.strip(" ()[]")}
    toks = {t.replace("tunis (lac)", "tunis lac") for t in toks}
    rest = {t for t in toks if t not in NOISE_LOC}
    return rest or ({"tunisie"} if toks & {"tunisie", "tunisia"} else set())


CHECKS = {
    "titre": ("title", "gold_title", _title_ok),
    "entreprise": ("company", "gold_company", _company_ok),
    "durée": ("duration", "gold_duration", lambda p, g: _nums(p) == _nums(g) and bool(_nums(g))),
    "localisation": ("location", "gold_location", lambda p, g: _places(p) == _places(g)),
}


def evaluate_fields(subjects) -> dict | None:
    path = config.ANNOTATIONS / "fields_gold.csv"
    if not path.exists():
        return None
    gold = pd.read_csv(path, dtype=str).fillna("")
    gold = gold[gold["gold_company"].str.strip() != ""]
    by_id = {s.id: s for s in subjects}
    res = {}
    for name, (attr, col, ok) in CHECKS.items():
        tp = fp = fn = 0
        for sid, g in zip(gold["subject_id"], gold[col]):
            s = by_id.get(sid)
            pred = getattr(s, attr, "") if s else ""
            g = "" if g == "∅" else g
            correct = bool(pred) and bool(g) and ok(pred, g)
            if pred and correct:
                tp += 1
            elif pred:
                fp += 1
            if g and not correct:
                fn += 1
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        res[name] = {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0,
                     "tp": tp, "fp": fp, "fn": fn}
    res["_n"] = len(gold)
    res["_found"] = sum(1 for sid in gold["subject_id"] if sid in by_id)
    return res
