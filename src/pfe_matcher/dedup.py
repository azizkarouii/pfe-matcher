"""Suppression des doublons : identifiant exact (entreprise + titre normalisés)
puis quasi-doublons (même entreprise, titres et contenus très proches)."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from .schema import Subject
from .text_utils import normalize


def _richness(s: Subject) -> int:
    return len(s.full_text()) + 50 * len(s.skills)


def same_company(a: str, b: str) -> bool:
    """Noms proches (« Telnet » / « TELNET Holding ») ou sigle (« IID » /
    « International Information Developments »)."""
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return False
    if fuzz.token_set_ratio(na, nb) >= 90:
        return True
    def initials(x):
        return "".join(w[0] for w in x.split() if len(w) >= 3)
    sa, sb = na.replace(" ", ""), nb.replace(" ", "")
    return (len(sa) >= 2 and sa == initials(nb)) or (len(sb) >= 2 and sb == initials(na))


def is_duplicate(k: Subject, s: Subject, threshold: int = 92,
                 secondary: frozenset[str] = frozenset()) -> bool:
    """Même entreprise (noms proches : « ATS Digital » / « ATS - Digital Dev », « Telnet » /
    « TELNET Holding ») et titres très proches, puis : début de description quasi identique, ou
    — entre deux sources différentes (book PDF et site publiant la même offre) — même contenu
    une fois reformaté. Face à un agrégateur (source secondaire, ex. PFEBooks, qui reformule
    les sujets des books), des titres très proches suffisent."""
    if not same_company(k.company, s.company):
        return False
    title = fuzz.token_set_ratio(normalize(k.title), normalize(s.title))
    if title >= threshold and             fuzz.ratio(normalize(k.description[:300]), normalize(s.description[:300])) >= 80:
        return True
    if k.source_file == s.source_file or title < 90:
        return False
    if k.source in secondary or s.source in secondary:
        return True
    return fuzz.token_set_ratio(normalize(k.description[:800]), normalize(s.description[:800])) >= 78


def deduplicate(subjects: list[Subject], threshold: int = 92,
                secondary: frozenset[str] = frozenset()) -> tuple[list[Subject], list[tuple[str, str]]]:
    """Retourne (sujets uniques, paires (gardé, supprimé)). Les sujets des sources secondaires
    (agrégateurs) passent en dernier : en cas de doublon, la version d'origine est gardée."""
    kept: list[Subject] = []
    removed: list[tuple[str, str]] = []
    for s in sorted(subjects, key=lambda x: (x.source in secondary, -_richness(x))):
        dup = next((k for k in kept if k.id == s.id or is_duplicate(k, s, threshold, secondary)), None)
        if dup:
            removed.append((dup.id, s.id))
        else:
            kept.append(s)
    if secondary and any(s.source in secondary for s in kept):
        kept, extra = semantic_dedup(kept, secondary)
        removed += extra
    return kept, removed


def _short_title(title: str) -> str:
    return re.sub(r"\s+-\s+[^-]{2,30}$", "", title)  # suffixe « - Singleton » ajouté par l'agrégateur


def semantic_dedup(subjects: list[Subject], secondary: frozenset[str], threshold: float = 0.67,
                   bad_threshold: float = 0.78) -> tuple[list[Subject], list[tuple[str, str]]]:
    """Doublons reformulés par un agrégateur (« Un coach personnel IA dans l'application. » ->
    « Coach personnel IA pour application de sport - Singleton ») : pour chaque entreprise, les
    sujets de l'agrégateur sont appariés un à un (affectation optimale) aux sujets d'origine de la
    même campagne, par similarité sémantique (moyenne titre seul / titre + description) ; une paire
    au-dessus du seuil est un doublon et la version de l'agrégateur est écartée."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    from .matching.rankers import get_model

    sec = [s for s in subjects if s.source in secondary]
    orig = [s for s in subjects if s.source not in secondary]
    groups: dict[tuple, tuple[list[Subject], list[Subject]]] = {}
    for s in sec:
        cands = [o for o in orig if (not o.campaign or not s.campaign or o.campaign == s.campaign)
                 and same_company(o.company, s.company)]
        if cands:
            groups.setdefault(tuple(o.id for o in cands), (cands, []))[1].append(s)
    if not groups:
        return subjects, []
    model = get_model()
    drop: dict[str, str] = {}      # sujet de l'agrégateur écarté -> sujet d'origine gardé
    replaced: dict[str, str] = {}  # sujet d'origine mal extrait écarté -> sujet de l'agrégateur gardé
    for cands, ws in groups.values():
        items = ws + cands
        full = model.encode([f"{x.title}. {x.description[:600]}" for x in items], normalize_embeddings=True)
        short = model.encode([_short_title(x.title) for x in items], normalize_embeddings=True)
        k = len(ws)
        sim = 0.5 * (full[:k] @ full[k:].T) + 0.5 * (short[:k] @ short[k:].T)
        for i, j in zip(*linear_sum_assignment(-sim)):
            if float(sim[i, j]) >= threshold:
                drop[ws[i].id] = cands[j].id
        # phase 2 : sujets d'origine au titre mal extrait (« DIRECTION MARKETING REF 16 »,
        # « Description du sujet ») -> comparaison sur la description seule ; en cas de doublon,
        # c'est la version de l'agrégateur, mieux structurée, qui est gardée
        matched = set(drop.values())
        rest = [s for s in ws if s.id not in drop]
        bad = [o for o in cands if o.id not in matched and bad_title(o.title)]
        if rest and bad:
            a = model.encode([f"{x.title}. {x.description[:800]}" for x in rest], normalize_embeddings=True)
            b = model.encode([_body(x.description) for x in bad], normalize_embeddings=True)
            sim2 = a @ b.T
            for i, j in zip(*linear_sum_assignment(-sim2)):
                if float(sim2[i, j]) >= bad_threshold:
                    replaced[bad[j].id] = rest[i].id
    keep_out = set(drop) | set(replaced)
    return ([s for s in subjects if s.id not in keep_out],
            [(o, s) for s, o in drop.items()] + [(s, o) for o, s in replaced.items()])


_BAD_TITLE = re.compile(r"(?i)^\s*(description du sujet|cycle ing[ée]nieur\b.*|direction [\w ]+?(\s*ref\.?\s*\w+)?|"
                        r"corporate [\w ]+?(\s*(ref\.?)?\s*\w+)?|[A-Z &]+-\d+\.?)\s*$")


def bad_title(title: str) -> bool:
    """Titre mal extrait : libellé de rubrique, fragment de phrase ou liste de technologies."""
    t = title.strip()
    return bool(_BAD_TITLE.match(t)) or t[:1].islower() or t.endswith(("/", ":")) \
        or (t.count(",") >= 2 and len(t) < 40)


def _body(description: str) -> str:
    """Description sans l'en-tête de fiche (« 77 DRS 027 Sujet: »)."""
    m = re.search(r"(?is)\bsujet\s*:?\s*\n?(.*)", description)
    return (m.group(1) if m else description)[:800]
