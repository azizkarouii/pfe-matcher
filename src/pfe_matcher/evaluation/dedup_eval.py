"""Évaluation du dédoublonnage (précision et rappel estimés sur échantillon annoté).

1. `build_dedup_sample` tire deux échantillons de paires, mélangés, sans afficher la règle :
   - « fusion » : paires réellement fusionnées, stratifiées par règle (titre+description,
     titre face à l'agrégateur, sémantique…) -> précision par règle ;
   - « quasi » : paires NON fusionnées juste sous le seuil sémantique (meilleur appariement
     d'un sujet de l'agrégateur avec un sujet d'origine de la même entreprise) -> part de
     doublons manqués, d'où un rappel estimé.
   Colonne à remplir : `label` = 1 (même sujet) / 0 (sujets différents).
2. `evaluate_dedup` calcule les métriques à partir du fichier annoté."""
from __future__ import annotations

import json
import random

import pandas as pd

from .. import config
from ..schema import Subject

GOLD = config.ANNOTATIONS / "dedup_gold.csv"
POPULATION = config.ANNOTATIONS / "dedup_population.json"  # effectifs par règle lors du tirage


def _row(kind: str, reason: str, score: float | None, a: Subject, b: Subject) -> dict:
    return {
        "kind": kind, "reason": reason, "score": "" if score is None else round(score, 3),
        "a_company": a.company, "a_source": a.source_file, "a_title": a.title,
        "a_desc": (a.description or "")[:350].replace("\n", " "),
        "b_company": b.company, "b_source": b.source_file, "b_title": b.title,
        "b_desc": (b.description or "")[:350].replace("\n", " "),
        "a_id": a.id, "b_id": b.id, "label": "", "notes": "",
    }


def near_misses(kept: list[Subject], secondary: frozenset[str], low: float = 0.55,
                high: float = 0.67) -> list[tuple[float, Subject, Subject]]:
    """Meilleure paire (affectation un à un) de chaque sujet de l'agrégateur conservé avec un
    sujet d'origine de la même entreprise, quand sa similarité est dans [low, high[."""
    from scipy.optimize import linear_sum_assignment

    from ..dedup import _short_title, encode_cached, same_company

    sec = [s for s in kept if s.source in secondary]
    orig = [s for s in kept if s.source not in secondary]
    groups: dict[tuple, tuple[list[Subject], list[Subject]]] = {}
    for s in sec:
        cands = [o for o in orig if (not o.campaign or not s.campaign or o.campaign == s.campaign)
                 and same_company(o.company, s.company)]
        if cands:
            groups.setdefault(tuple(o.id for o in cands), (cands, []))[1].append(s)
    out = []
    for cands, ws in groups.values():
        items = ws + cands
        full = encode_cached([f"{x.title}. {x.description[:600]}" for x in items])
        short = encode_cached([_short_title(x.title) for x in items])
        k = len(ws)
        sim = 0.5 * (full[:k] @ full[k:].T) + 0.5 * (short[:k] @ short[k:].T)
        for i, j in zip(*linear_sum_assignment(-sim)):
            if low <= float(sim[i, j]) < high:
                out.append((float(sim[i, j]), cands[j], ws[i]))
    return out


def replaced_pairs(store, kept: list[Subject], secondary: frozenset[str],
                   threshold: float = 0.78) -> list[tuple[float, Subject, Subject]]:
    """Paires (sujet de l'agrégateur gardé, sujet d'origine au titre défectueux remplacé).
    Les sujets remplacés sont désactivés en base : on les y relit pour reconstituer les paires."""
    from scipy.optimize import linear_sum_assignment

    from ..dedup import _body, bad_title, encode_cached, same_company

    active = {s.id for s in kept}
    gone = [s for s in store.subjects(active_only=False)
            if s.id not in active and s.source not in secondary and bad_title(s.title)]
    sec = [s for s in kept if s.source in secondary]
    out = []
    for comp in {s.company for s in gone}:
        bad = [s for s in gone if s.company == comp]
        ws = [s for s in sec if same_company(s.company, comp)
              and any(not b.campaign or b.campaign == s.campaign for b in bad)]
        if not ws:
            continue
        a = encode_cached([f"{x.title}. {x.description[:800]}" for x in ws])
        b = encode_cached([_body(x.description) for x in bad])
        sim = a @ b.T
        for i, j in zip(*linear_sum_assignment(-sim)):
            if float(sim[i, j]) >= threshold:
                out.append((float(sim[i, j]), ws[i], bad[j]))
    return out


def build_dedup_sample(per_reason: int = 15, n_near: int = 40, seed: int = 11) -> tuple:
    """Écrit data/annotations/dedup_gold.csv (les étiquettes déjà saisies sont conservées)."""
    from ..dedup import deduplicate
    from ..ingest import gather_subjects
    from ..store import Store

    store = Store()
    subjects, _, _, secondary = gather_subjects(store)
    reasons: dict[str, str] = {}
    kept, removed = deduplicate(subjects, secondary=secondary, reasons=reasons)
    by_id = {s.id: s for s in subjects}
    rng = random.Random(seed)
    by_reason: dict[str, list[tuple[str, str]]] = {}
    for keep_id, rem_id in removed:
        if keep_id != rem_id:  # identifiant identique : doublon exact, rien à juger
            by_reason.setdefault(reasons.get(rem_id, "?"), []).append((keep_id, rem_id))
    rows = []
    for reason, pairs in sorted(by_reason.items()):
        for keep_id, rem_id in rng.sample(pairs, min(per_reason, len(pairs))):
            rows.append(_row("fusion", reason, None, by_id[keep_id], by_id[rem_id]))
    rep = replaced_pairs(store, kept, secondary)
    for score, keep, gone in rng.sample(rep, min(per_reason, len(rep))):
        rows.append(_row("fusion", "sémantique (titre défectueux remplacé)", score, keep, gone))
    by_reason["sémantique (titre défectueux remplacé)"] = [(k.id, g.id) for _, k, g in rep]
    near = near_misses(kept, secondary)
    for score, a, b in rng.sample(near, min(n_near, len(near))):
        rows.append(_row("quasi", "sous le seuil sémantique", score, a, b))
    rng.shuffle(rows)
    df = pd.DataFrame(rows)
    df.insert(0, "pair_id", range(1, len(df) + 1))
    if GOLD.exists():  # conserve les étiquettes déjà saisies
        old = pd.read_csv(GOLD, dtype=str).fillna("")
        old = old[old["label"].str.strip() != ""].set_index(["a_id", "b_id"])[["label", "notes"]]
        df = df.set_index(["a_id", "b_id"])
        df.update(old)
        df = df.reset_index()
    df.to_csv(GOLD, index=False, encoding="utf-8-sig")
    population = {r: len(p) for r, p in by_reason.items()}
    population["quasi"] = len(near)
    POPULATION.write_text(json.dumps(population, ensure_ascii=False, indent=1), encoding="utf-8")
    return GOLD, population


def evaluate_dedup(population: dict[str, int] | None = None) -> dict | None:
    """Précision par règle, part de doublons parmi les quasi-doublons et rappel estimé.
    Sans `population` (effectifs par règle), le rappel n'est pas extrapolé."""
    if not GOLD.exists():
        return None
    if population is None and POPULATION.exists():
        population = json.loads(POPULATION.read_text(encoding="utf-8"))
    df = pd.read_csv(GOLD, dtype=str).fillna("")
    df = df[df["label"].isin(["0", "1"])]
    if df.empty:
        return None
    df["y"] = df["label"].astype(int)
    fus, near = df[df["kind"] == "fusion"], df[df["kind"] == "quasi"]
    per_reason = {r: {"n": len(g), "precision": float(g["y"].mean())} for r, g in fus.groupby("reason")}
    res = {"n_pairs": len(df), "per_reason": per_reason,
           "precision": float(fus["y"].mean()) if len(fus) else None,
           "near_n": len(near), "near_dup_rate": float(near["y"].mean()) if len(near) else None}
    if population and len(near):
        tp = sum(population.get(r, 0) * v["precision"] for r, v in per_reason.items())
        fn = population.get("quasi", 0) * res["near_dup_rate"]
        res.update(tp_est=tp, fn_est=fn, recall_est=tp / (tp + fn) if tp + fn else None,
                   population=population)
    return res
