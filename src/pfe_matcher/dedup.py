"""Suppression des doublons : identifiant exact (entreprise + titre normalisés)
puis quasi-doublons (même entreprise, titres et contenus très proches)."""
from __future__ import annotations

from rapidfuzz import fuzz

from .schema import Subject
from .text_utils import normalize


def _richness(s: Subject) -> int:
    return len(s.full_text()) + 50 * len(s.skills)


def is_duplicate(k: Subject, s: Subject, threshold: int = 92) -> bool:
    """Même entreprise (noms proches : « ATS Digital » / « ATS - Digital Dev ») et titres très
    proches, puis : début de description quasi identique, ou — entre deux sources différentes
    (book PDF et site carrières publiant la même offre) — même contenu une fois reformaté."""
    if fuzz.token_set_ratio(normalize(k.company), normalize(s.company)) < 90:
        return False
    title = fuzz.token_set_ratio(normalize(k.title), normalize(s.title))
    if title >= threshold and             fuzz.ratio(normalize(k.description[:300]), normalize(s.description[:300])) >= 80:
        return True
    return title >= 90 and k.source_file != s.source_file and         fuzz.token_set_ratio(normalize(k.description[:800]), normalize(s.description[:800])) >= 78


def deduplicate(subjects: list[Subject], threshold: int = 92) -> tuple[list[Subject], list[tuple[str, str]]]:
    """Retourne (sujets uniques, paires (gardé, supprimé))."""
    kept: list[Subject] = []
    removed: list[tuple[str, str]] = []
    for s in sorted(subjects, key=_richness, reverse=True):
        dup = next((k for k in kept if k.id == s.id or is_duplicate(k, s, threshold)), None)
        if dup:
            removed.append((dup.id, s.id))
        else:
            kept.append(s)
    return kept, removed
