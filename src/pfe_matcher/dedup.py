"""Suppression des doublons : identifiant exact (entreprise + titre normalisés)
puis quasi-doublons (même entreprise, titres et contenus très proches)."""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache

from rapidfuzz import fuzz

from .schema import Subject
from .text_utils import normalize


def _richness(s: Subject) -> int:
    return len(s.full_text()) + 50 * len(s.skills)


@lru_cache(maxsize=None)
def _same_company_norm(na: str, nb: str) -> bool:
    if not na or not nb:
        return False
    if fuzz.token_set_ratio(na, nb) >= 90:
        return True

    def initials(x):
        return "".join(w[0] for w in x.split() if len(w) >= 3)
    sa, sb = na.replace(" ", ""), nb.replace(" ", "")
    return (len(sa) >= 2 and sa == initials(nb)) or (len(sb) >= 2 and sb == initials(na))


def same_company(a: str, b: str) -> bool:
    """Noms proches (« Telnet » / « TELNET Holding ») ou sigle (« IID » /
    « International Information Developments »)."""
    return _same_company_norm(*sorted((normalize(a), normalize(b))))


_REF = re.compile(r"\b[A-Z]{2,}[A-Z0-9]*[-_/]?[A-Z]*\d{1,3}(?:[-/]\d{1,3})?\b")


def _ref_codes(text: str) -> set[str]:
    """Codes de référence cités en début de description (« SCM-01 », « TAC-DIG002/27 »)."""
    return set(_REF.findall(text[:400]))


def is_duplicate(k: Subject, s: Subject, threshold: int = 92,
                 secondary: frozenset[str] = frozenset()) -> bool:
    """Même entreprise (noms proches : « ATS Digital » / « ATS - Digital Dev », « Telnet » /
    « TELNET Holding ») et titres très proches, puis : début de description quasi identique, ou
    — entre deux sources différentes (book PDF et site publiant la même offre) — même contenu
    une fois reformaté. Face à un agrégateur (source secondaire, ex. PFEBooks, qui reformule
    les sujets des books), des titres très proches suffisent."""
    return duplicate_reason(k, s, threshold, secondary) is not None


def duplicate_reason(k: Subject, s: Subject, threshold: int = 92,
                     secondary: frozenset[str] = frozenset()) -> str | None:
    """Règle qui fait de `s` un doublon de `k` (None sinon) : voir is_duplicate."""
    if not same_company(k.company, s.company):
        return None
    # une même source ne publie pas deux fois le même sujet sous deux titres : des titres
    # différents y désignent des variantes distinctes (« (Tunis) » / « (Sfax) », « - Ingénieur
    # mécanique » / « - Ingénieur automatisme », « CRM » / « SRM ») au texte d'introduction commun
    if k.source_file == s.source_file:
        if normalize(k.title) != normalize(s.title):
            return None
        # même titre mais références différentes (« TAC-DIG002/27 » / « TAC-DIG003/27 »)
        ra, rb = _ref_codes(k.description), _ref_codes(s.description)
        if ra and rb and ra != rb:
            return None
    title = fuzz.token_set_ratio(normalize(k.title), normalize(s.title))
    if title >= threshold and \
            fuzz.ratio(normalize(k.description[:300]), normalize(s.description[:300])) >= 80:
        return "titre+description"
    if k.source_file == s.source_file or title < 90:
        return None
    if k.source in secondary or s.source in secondary:
        return "titre (agrégateur)"
    if fuzz.token_set_ratio(normalize(k.description[:800]), normalize(s.description[:800])) >= 78:
        return "titre+contenu (sources différentes)"
    return None


def deduplicate(subjects: list[Subject], threshold: int = 92, secondary: frozenset[str] = frozenset(),
                reasons: dict[str, str] | None = None) -> tuple[list[Subject], list[tuple[str, str]]]:
    """Retourne (sujets uniques, paires (gardé, supprimé)). Les sujets des sources secondaires
    (agrégateurs) passent en dernier : en cas de doublon, la version d'origine est gardée.
    Les comparaisons se font uniquement entre sujets d'entreprises au nom proche (index par
    entreprise) : le coût ne croît plus avec le carré de la taille du corpus."""
    kept: list[Subject] = []
    kept_ids: dict[str, Subject] = {}
    by_company: dict[str, list[Subject]] = {}
    removed: list[tuple[str, str]] = []
    for s in sorted(subjects, key=lambda x: (x.source in secondary, -_richness(x))):
        dup = kept_ids.get(s.id)
        why = "identifiant identique" if dup is not None else None
        if dup is None:
            ns = normalize(s.company)
            for name, group in by_company.items():
                if _same_company_norm(*sorted((name, ns))):
                    for k in group:
                        why = duplicate_reason(k, s, threshold, secondary)
                        if why:
                            dup = k
                            break
                    if dup:
                        break
        if dup:
            removed.append((dup.id, s.id))
            if reasons is not None:
                reasons[s.id] = why
        else:
            kept.append(s)
            kept_ids[s.id] = s
            by_company.setdefault(normalize(s.company), []).append(s)
    if secondary and any(s.source in secondary for s in kept):
        kept, extra = semantic_dedup(kept, secondary)
        removed += extra
        if reasons is not None:
            sec_ids = {s.id for s in subjects if s.source in secondary}
            for _, rem_id in extra:
                reasons[rem_id] = ("sémantique (agrégateur écarté)" if rem_id in sec_ids
                                   else "sémantique (titre défectueux remplacé)")
    return kept, removed


_EMB: dict | None = None


def encode_cached(texts: list[str]):
    """Embeddings normalisés, mis en cache sur disque par texte : le dédoublonnage sémantique
    ne recalcule que les textes nouveaux."""
    import pickle

    import numpy as np

    from . import config
    from .matching.rankers import embed
    global _EMB
    path = config.PROCESSED / "emb_cache" / "dedup_texts.pkl"
    if _EMB is None:
        _EMB = pickle.loads(path.read_bytes()) if path.exists() else {}
    keys = [hashlib.sha1((config.EMBEDDING_MODEL + "|" + t).encode(), usedforsecurity=False).hexdigest()[:20] for t in texts]
    todo = [i for i, k in enumerate(keys) if k not in _EMB]
    if todo:
        vecs = embed([texts[i] for i in todo])
        for i, v in zip(todo, vecs):
            _EMB[keys[i]] = v.astype(np.float32)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(_EMB))
    return np.stack([_EMB[k] for k in keys]) if keys else np.zeros((0, 1), dtype=np.float32)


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
    drop: dict[str, str] = {}      # sujet de l'agrégateur écarté -> sujet d'origine gardé
    replaced: dict[str, str] = {}  # sujet d'origine mal extrait écarté -> sujet de l'agrégateur gardé
    for cands, ws in groups.values():
        items = ws + cands
        full = encode_cached([f"{x.title}. {x.description[:600]}" for x in items])
        short = encode_cached([_short_title(x.title) for x in items])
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
            a = encode_cached([f"{x.title}. {x.description[:800]}" for x in rest])
            b = encode_cached([_body(x.description) for x in bad])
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
