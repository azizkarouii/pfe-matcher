"""Explication d'un score : compétences communes, manquantes, proches
(même catégorie), et passage du CV le plus proche du sujet."""
from __future__ import annotations

from ..cv_parser import CVProfile
from ..schema import Subject
from ..skills import get_extractor
from .profession import mismatch
from .rankers import skill_weight

IGNORED_IN_GAPS = {"Langues", "Soft skills"}


def explain(cv: CVProfile, s: Subject, evidence: str | None = None) -> dict:
    ext = get_extractor()
    cv_sk = set(cv.skills)
    req = set(s.skills)
    matched = sorted(req & cv_sk, key=lambda k: (-skill_weight(k), k))
    missing = [k for k in sorted(req - cv_sk) if ext.category(k) not in IGNORED_IN_GAPS]
    cv_by_cat: dict[str, list[str]] = {}
    for k in cv_sk:
        cv_by_cat.setdefault(ext.category(k), []).append(k)
    near = {k: sorted(cv_by_cat[ext.category(k)]) for k in missing if ext.category(k) in cv_by_cat}
    demonstrated = sorted(set(matched) & set(cv.demonstrated_skills))
    norm = lambda xs: {x.lower().replace(" ", ""): x for x in xs}
    cv_extra, s_extra = norm(getattr(cv, "extra_skills", [])), norm(getattr(s, "extra_skills", []))
    matched_extra = sorted(s_extra[k] for k in s_extra.keys() & cv_extra.keys())

    parts = []
    other_job = mismatch(cv, s)
    if other_job:
        parts.append(f"métier éloigné de votre CV ({other_job}) : sujet déclassé par la méthode hybride")
    if matched:
        parts.append(f"{len(matched)}/{len(req)} compétences demandées présentes ({', '.join(matched[:6])})")
    if demonstrated:
        parts.append(f"dont {len(demonstrated)} mises en pratique en projet/expérience")
    if matched_extra:
        parts.append(f"autres technologies communes : {', '.join(matched_extra[:4])}")
    if missing:
        parts.append(f"à acquérir : {', '.join(missing[:6])}")
    if near:
        k, v = next(iter(near.items()))
        parts.append(f"proche : {k} ≈ {', '.join(v[:2])}")
    if not req:
        parts.append("aucune compétence explicite dans le sujet : score basé sur le texte")
    return {
        "matched_skills": matched,
        "missing_skills": missing,
        "related_skills": near,
        "demonstrated_skills": demonstrated,
        "matched_extra": matched_extra,
        "subject_extra": sorted(s_extra.values()),
        "coverage": round(sum(skill_weight(k) for k in matched) / max(1e-9, sum(skill_weight(k) for k in req)), 3)
        if req else None,
        "cv_evidence": evidence,
        "summary": " ; ".join(parts),
    }
