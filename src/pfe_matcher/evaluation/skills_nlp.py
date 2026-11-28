"""Comparaison « dictionnaire seul » vs « dictionnaire + NLP » pour l'extraction de
compétences, sur data/annotations/extraction_gold.csv (40 sujets).

- P/R/F1 (micro) sur les compétences de la taxonomie (référence = noms de la taxonomie) ;
- nombre de compétences hors taxonomie trouvées (non mesurables par la référence :
  leur précision est estimée à part sur un échantillon jugé à la main) ;
- sensibilité au seuil de liaison tau (analyse, pas réglage)."""
from __future__ import annotations

import pandas as pd

from .. import config
from ..skill_nlp import extract_skills_nlp, requirement_text
from .metrics import extraction_scores

METHODS = ("dict", "dict+emb", "dict+gliner", "dict+gliner+emb")


def _gold(subjects):
    path = config.ANNOTATIONS / "extraction_gold.csv"
    df = pd.read_csv(path, dtype=str).fillna("")
    by_id = {s.id: s for s in subjects}
    out = []
    for sid, g in zip(df["subject_id"], df["gold_skills"]):
        if sid in by_id and g.strip():
            out.append((by_id[sid], {x.strip() for x in g.split(";") if x.strip()}))
    return out


def compare(subjects, methods=METHODS, taus=(0.70, 0.75, 0.80, 0.85, 0.90)) -> dict:
    gold = _gold(subjects)
    res, extras = {}, {}
    for m in methods:
        pairs, n_extra, ex = [], 0, []
        for s, g in gold:
            r = extract_skills_nlp(s.skill_text(), requirement_text(s), method=m)
            pairs.append((set(r["taxonomy"]), g))
            n_extra += len(r["extra"])
            ex += [(s.title[:50], e) for e in r["extra"]]
        sc = extraction_scores(pairs)["micro"]
        res[m] = {**{k: round(v, 3) for k, v in sc.items()}, "hors_taxonomie": n_extra}
        extras[m] = ex
    judged_path = config.ANNOTATIONS / "extra_skills_judged.csv"
    if judged_path.exists():  # précision des termes hors taxonomie (jugés terme par terme)
        jd = pd.read_csv(judged_path, dtype=str).fillna("")
        valid = {t for t, ok in zip(jd["terme"], jd["est_competence"]) if ok == "1"}
        known = set(jd["terme"])
        for m, ex in extras.items():
            uniq = {e for _, e in ex}
            judged = uniq & known
            if judged:
                res[m]["precision_hors_taxo"] = round(len(judged & valid) / len(judged), 3)
                res[m]["couverture_hors_taxo"] = round(len(uniq & valid) / max(1, len(valid)), 3)
    sens = {}
    for t in taus:
        pairs = [(set(extract_skills_nlp(s.skill_text(), requirement_text(s), "dict+emb", tau=t)["taxonomy"]), g)
                 for s, g in gold]
        sens[t] = {k: round(v, 3) for k, v in extraction_scores(pairs)["micro"].items()}
    return {"n": len(gold), "methods": res, "sensitivity_tau": sens, "extras": extras}
