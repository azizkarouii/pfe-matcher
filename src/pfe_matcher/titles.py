"""Réparation des titres mal extraits par l'analyseur générique, et regroupement des sujets éclatés.

Trois défauts reviennent dans les books : une rubrique prise pour le titre (« Département Projets »,
« Le contexte »), une étiquette ou un code (« 1 Trainee », « TELECOM-01. »), et un titre coupé
(« après sertissage »). La page est alors relue : libellé explicite (« Sujet : … »), texte à droite
d'un code, lignes voisines d'un titre coupé, sinon plus gros texte de la page qui ne soit ni une
rubrique ni un en-tête répété dans le book. Si la page ne suffit pas, `aggregator_title` reprend le
titre du doublon publié par l'agrégateur.

L'identifiant du sujet est conservé : sa date d'ajout, ses notifications et ses annotations restent valables."""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import config
from .schema import Subject
from .text_utils import normalize

log = logging.getLogger(__name__)
VERSION = "6"
CACHE_PATH = config.PROCESSED / "title_cache.json"
OVERRIDES_PATH = config.SOURCES.parent / "title_overrides.json"

# rubriques, étiquettes et codes : jamais un titre de sujet
_GENERIC = re.compile(
    r"(?i)^\W*("
    r"d[ée]partement\b.*|department\b.*|direction\s+(de|des|du|financi|marketing|technolog|g[ée]n[ée]r).*|"
    r"p[ôo]le\s[^:]*|.*& innovation produits|[ée]quipe\s*:.*|corporate\s.*ref.*|.*\bref\.?\s*\d{1,3}\s*$|"
    r"(le )?contexte( (et|&) .*)?|the context|description( du (sujet|projet))?|objectifs?( du (stage|projet))?|"
    r"travail\s*[àa]\s*r[ée]aliser|.*travail a r[ée]aliser|vos t[âa]ches|fonctionnalit[ée]s attendues|fonctionnement attendu|"
    r"missions?( principales)?|le contexte et vos objectifs|"
    r"\d+(\s*[-àa]\s*\d+)?\s*(trainees?|stagiaires?|interns?|positions?|profils?|encadrant.*|mois|months)|"
    r"de\s*\d\s*[àa]\s*\d\s*mois|r[ée]f\s*[.:].*|le stagiaire .*|"
    r"indiquer dans l'objet.*|sujets?\s*\d*|projets?\s*\d*|topic\s*\d*"
    r")\W*$")
_CODE = re.compile(r"^\W*[A-Z][A-Z& .\-]{1,20}-\s?\d{1,3}(-\d{1,3})?\W*$")
_HASH = re.compile(r"^#\w+$|^\[.*\]$")
# mot de liaison final : le titre continue sur la ligne suivante
_CUT_END = re.compile(r"(?i)(\b(de|du|des|le|la|les|un|une|et|ou|en|[àa]|au|aux|dans|pour|par|sur|avec|via|"
                      r"and|or|of|the|for|with|to|in|on)|[&,/:]|\b[dl]['’])\s*$")
_LABEL = re.compile(
    r"(?i)^\W*(?:intitul[ée](?:\s+du\s+\w+)?|titre(?:\s+du\s+\w+)?|project title|(?:sujet|subject|topic|projet)(?:\s*n[°o]\.?)?)"
    r"\s*\d{0,3}\s*(?:[:.–—-]+\s*(.*)|)$")
# ligne d'en-tête « Niveau : … », « Mots-clés … » : décrit le sujet, n'en est pas le titre
_FIELD = re.compile(r"(?i)^\W*(niveau|sp[ée]cialit[ée]s?|priorit[ée]|mots?[- ]cl[ée]s?|keywords?|encadr\w*|dur[ée]e|technolog\w*|"
                    r"outils|tools|nombre de|profil|comp[ée]tences|r[ée]f\w*)\b[^:]{0,25}:|^\W*project type|"
                    r"^\W*(cycle ing[ée]nieur|bac\s*\+|master|licence)\b")
# page de suite : le sujet est celui de la page précédente
_CONTINUED = re.compile(r"(?i)^\W*(fonctionnalit[ée]s attendues|fonctionnement attendu|le contexte et vos objectifs)\W*$")
# pages qui ne sont pas des sujets (candidature, calendrier, présentation)
_NOT_SUBJECT = re.compile(
    r"(?i)^\W*(je postule|passez l'entretien|selection process|embauche|exercice|autres stages|close mentoring|"
    r"tutorat d[ée]di[ée]|planning pr[ée]visionnel|parcours it|attitude first|d[ée]roulement d'un pfe.*|"
    r"\d{1,2} (janvier|f[ée]vrier|mars|avril|septembre|octobre|novembre|d[ée]cembre) \d{4}|\S+@\S+|lettre de motivation|"
    r"retours d'exp[ée]rience|int[ée]gration encadr[ée]e|joint projects|of your chosen topics|montr[ée] en soutenance|"
    r"jj mois.*|projet de fin d'[ée]tudes|les projets|jusqu'[àa] six mois.*|comprendre \w+|partager|\d mondes.*|"
    r"comment (postuler|candidater).*|how to apply|qui sommes[- ]nous|pourquoi nous rejoindre|pick your topic|"
    r"\d+ topics across.*|contexte & objectifs|bien encadr[ée])\W*$")


def _words(t: str) -> list[str]:
    return re.findall(r"[A-Za-zÀ-ÿ]{2,}", t)


def is_generic(title: str) -> bool:
    """Rubrique, étiquette ou code."""
    t = title.strip()
    return bool(_GENERIC.match(t) or _CODE.match(t) or _HASH.match(t)) or not _words(t)


def is_cut(title: str) -> bool:
    """Début ou fin manquants : commence par une minuscule, ou finit sur un mot de liaison."""
    t = title.strip()
    first = re.match(r"[^\W\d_]+", t)
    starts_low = bool(first and first.group(0).islower() and not re.match(r"[a-z]{1,2}-?[A-Z]", t))
    return starts_low or bool(_CUT_END.search(t))


def is_bad(title: str) -> bool:
    return is_generic(title) or is_cut(title) or len(title.strip()) < 8


# --- relecture de la page ------------------------------------------------------------------------
def _clean(t: str) -> str:
    from .parsers.auto import clean_title
    t = re.sub(r"\s+", " ", t.replace(" | ", " ").replace("’", "'")).strip(" -–:·•|_\"«»")
    t = re.sub(r"(?i)^(?:sujet|projet|project|topic|subject|pfe)\s*(?:n°\s*)?\d{1,3}\s*[:|.–—-]\s*", "", t)
    t = (clean_title(t) or t).strip()
    return (t if t.endswith("...") else t.rstrip("."))[:250]


def _ok(t: str, headers: set[str]) -> bool:
    return (12 <= len(t) <= 230 and (len(_words(t)) >= 2 or len(t) >= 14) and t[0].isalnum() and not is_bad(t)
            and normalize(t) not in headers and not _FIELD.match(t) and t.count(",") < 5)


def _unique(lines: list) -> list:
    """Lignes superposées (texte dessiné deux ou trois fois pour simuler un gras) ramenées à une."""
    seen, out = set(), []
    for l in lines:
        k = (normalize(l.text), round(l.y0 / 4), round(l.x0 / 6))
        if k not in seen:
            seen.add(k)
            out.append(l)
    return out


def _block(lines: list, first, tol: float, skip, indent: float = 2.5) -> list:
    """Première ligne et celles qui la prolongent : dessous, alignées, même taille, même graisse."""
    out = [first]
    for l in sorted(lines, key=lambda l: l.y0):
        prev = out[-1]
        if l is first or l.y0 <= prev.y0 + 0.4 * prev.size:
            continue
        if l.y0 - prev.y1 > 0.8 * first.size:
            break
        centered = abs((l.x0 + l.x1) - (first.x0 + first.x1)) < 6 * first.size and indent > 1
        if (abs(l.x0 - first.x0) < indent * first.size or centered) and abs(l.size - first.size) <= tol * first.size \
                and l.bold == first.bold:
            if skip(l) and not _CUT_END.search(prev.text):
                break
            out.append(l)
            if len(out) == 9:
                break
    return out


def _first_of_block(lines: list, l, tol: float, skip):
    """Remonte à la première ligne du titre dont `l` fait partie."""
    while True:
        up = [x for x in lines if x is not l and abs(x.x0 - l.x0) < 2.5 * l.size and x.bold == l.bold
              and abs(x.size - l.size) <= tol * l.size and -0.5 * l.size <= l.y0 - x.y1 < 0.8 * l.size
              and x.y0 < l.y0 and not skip(x)]
        if not up:
            return l
        l = max(up, key=lambda x: x.y0)


def refine(lines: list, title: str, headers: set[str], ocr: bool = False,
           used: set[str] = frozenset()) -> tuple[str, str]:
    """(meilleur titre trouvé dans la page, méthode), ou (« », « ») si rien de fiable."""
    from .parsers.auto import LABEL_WORDS, body_size
    lines = _unique(lines)
    if not lines:
        return "", ""
    tol = 0.35 if ocr else 0.12

    def skip(l) -> bool:
        t = l.text.strip()
        return bool(LABEL_WORDS.match(t) or _LABEL.match(t)) or is_generic(t) \
            or bool(_FIELD.match(t)) or normalize(t) in headers

    def good(block, head: str = "") -> str:
        t = _clean(" ".join([head] * bool(head) + [l.text for l in block]))
        if ocr:  # « 1 » isolé venu d'une colonne voisine (« nombre de stagiaires »)
            t = re.sub(r"(?<=\w) (?:1|[A-Z][A-Za-z]{1,3}-\d{2}-\d{2}) (?=[a-zà-ÿ])", " ", t)
        return t if _ok(t, headers) and normalize(t) not in used else ""

    ys = sorted(lines, key=lambda l: (l.y0, l.x0))
    nt = normalize(title)
    cur = [l for l in ys if len(l.text.strip()) >= 4 and (normalize(l.text) in nt or nt in normalize(l.text))]

    # 1) libellé explicite : « Sujet : X », « Project title: » suivi du titre
    labelled = []
    for l in ys:
        m = _LABEL.match(l.text)
        if not m:
            continue
        rest = (m.group(1) or "").strip()
        if len(rest) >= 8:
            t = good(_block(lines, l, tol, skip)[1:], rest[:1].upper() + rest[1:])
        else:
            below = [x for x in ys if x.y0 >= l.y0 + 0.5 * l.size and x.y0 - l.y1 < 3 * l.size
                     and (abs(x.x0 - l.x0) < 4 * l.size or x.x0 < l.x0 < x.x1) and not skip(x)]
            t = ""
            if below:  # après un libellé, une minuscule initiale n'est pas le signe d'un titre coupé
                first, *cont = _block(lines, below[0], tol, skip)
                t = good(cont, first.text[:1].upper() + first.text[1:])
        if t:
            labelled.append(t)
    if labelled:  # plusieurs sujets sur la page : celui qui prolonge le titre actuel d'abord
        return next((t for t in labelled if nt in normalize(t)), labelled[0]), "libellé"
    # 2) code suivi du titre sur la même ligne : « TELECOM-01. | Intelligent Wi-Fi Mesh… »
    if _CODE.match(title):
        for c in cur:
            row = [x for x in ys if x.x0 >= c.x1 - 2 and abs(x.y0 - c.y0) < 0.5 * c.size and x.size >= 0.9 * c.size]
            t = good(_block(lines, row[0], tol, skip)) if row else ""
            if t:
                return t, "code"
    body = body_size(lines)
    # 3) titre coupé : lignes jointives au-dessus et au-dessous
    if is_cut(title) and not is_generic(title) and cur and max(l.size for l in cur) > 1.15 * body:
        block = [cur[0]]
        for step in (-1, 1):
            while len(block) < 6:
                ref = block[0] if step < 0 else block[-1]
                near = [x for x in ys if x not in block and abs(x.x0 - ref.x0) < 2.5 * ref.size
                        and 0.65 <= x.size / ref.size <= 1.5 and not skip(x)
                        and (-0.4 * ref.size <= (ref.y0 - x.y1 if step < 0 else x.y0 - ref.y1) < 0.9 * ref.size)]
                if not near or (step > 0 and not _CUT_END.search(ref.text) and ref.text not in title):
                    break
                block.insert(0, near[-1]) if step < 0 else block.append(near[0])
        t = good(block)
        if t:
            return t, "coupé"
    # 4) plus gros texte restant de la page (à taille égale, sous la rubrique d'abord)
    top = min((l.y0 for l in cur), default=0)
    cands = [l for l in ys if (len(_words(l.text)) >= 2 or len(l.text.strip()) >= 14) and not skip(l)]
    for size in sorted({round(l.size, 1) for l in cands}, reverse=True):
        if size < body * 0.95:
            break
        same = [l for l in cands if abs(l.size - size) <= 0.05 * size]
        for i, l in enumerate(sorted(same, key=lambda l: (l.y0 < top, l.y0))):
            if size > 1.08 * body:
                t = good(_block(lines, _first_of_block(lines, l, tol, skip), tol, skip))
            else:  # titre à la taille du texte : seulement la première ligne, sans les puces en retrait
                t = good(_block(lines, l, tol, skip, indent=0.4)) if i == 0 else ""
            if t:
                return t, "taille"
    return "", ""


def _load_cache() -> dict:
    c = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    return c if c.get("version") == VERSION else {"version": VERSION}


def _file_titles(path: Path, subs: list[Subject], headers: set[str]) -> dict[str, tuple[str, str]]:
    """{id: (nouveau titre, méthode)} pour les sujets d'un book à relire."""
    import pymupdf
    from dataclasses import replace
    from .parsers.auto import ocr_lines, unspace
    from .parsers.base import page_lines
    wanted, pages, ocr = {s.page for s in subs}, {}, set()
    with pymupdf.open(path) as doc:
        for p in doc:
            lines = page_lines(p)
            if p.number + 1 in wanted and sum(len(l.text) for l in lines) < 80:  # page en image
                lines = ocr_lines(p)
                ocr.add(p.number + 1)
            pages[p.number + 1] = [replace(l, text=unspace(l.text)) for l in lines if l.size >= 3]
    freq = Counter()
    for pg in pages.values():
        freq.update({normalize(l.text) for l in pg if len(l.text.strip()) > 3})
    headers = headers | {t for t, n in freq.items() if n >= 3}
    out: dict[str, tuple[str, str]] = {}
    used: dict[int, set[str]] = defaultdict(set)
    for s in subs:
        if s.page not in pages:
            continue
        t, how = refine(pages[s.page], s.title, headers, s.page in ocr,
                        used[s.page] if is_generic(s.title) or normalize(s.title) in headers else frozenset())
        if t:
            used[s.page].add(normalize(t))
        out[s.id] = (t, how)
    return out


def repair_titles(subjects: list[Subject], root: Path = config.RAW_BOOKS) -> int:
    """Corrige sur place les titres défectueux des sujets issus de l'analyseur générique."""
    by_file: dict[str, list[Subject]] = defaultdict(list)
    for s in subjects:
        if s.extraction_method.startswith("auto") and s.source_file:
            by_file[s.source_file].append(s)
    cache, n = _load_cache(), 0
    for key, subs in by_file.items():
        pages: dict[str, set] = defaultdict(set)
        per_page = Counter(s.page for s in subs)
        twice = Counter((s.page, normalize(s.title)) for s in subs)
        for s in subs:
            if per_page[s.page] == 1:  # une page à plusieurs sujets est souvent un sommaire
                pages[normalize(s.title)].add(s.page)
        repeated = {t for t, p in pages.items() if len(p) >= 3}  # rubrique répétée dans le book
        todo = [s for s in subs if not getattr(s, "_fixed", False) and (is_bad(s.title) or normalize(s.title) in repeated
                or twice[(s.page, normalize(s.title))] > 1)]
        if any(s.id not in cache for s in todo):
            try:
                cache.update(_file_titles(root / key, todo, repeated))
                CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            except Exception as e:
                log.warning("titres non relus dans %s : %s", key, e)
        for s in todo:
            new, how = cache.get(s.id) or ("", "")
            old = normalize(s.title)
            rubric = is_generic(s.title) or old in repeated
            if new and normalize(new) != old and (rubric or old in normalize(new)
                                                  or s.title[:1].islower()):
                # titre trouvé d'après sa seule taille : celui de l'agrégateur, s'il existe, est plus sûr
                s._unsure = old not in normalize(new) and (how == "taille" or not rubric)
                s._bad_title, s.title = s.title, new
                n += 1
            elif rubric:
                s._unsure = True  # rubrique sans titre trouvé : l'agrégateur peut encore le donner
    return n


def apply_overrides(subjects: list[Subject]) -> list[Subject]:
    """Titres saisis à la main (pages en image) ; une page déclarée « null » est écartée."""
    data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8")) if OVERRIDES_PATH.exists() else {}
    out = []
    for s in subjects:
        pages = data.get(Path(s.source_file).stem.split(" - ")[-1]) if s.extraction_method.startswith("auto") else None
        if isinstance(pages, dict) and str(s.page) in pages:
            title = pages[str(s.page)]
            if title is None:
                continue
            s._bad_title, s.title, s._fixed = s.title, title, True
        out.append(s)
    return out


# --- sujets éclatés --------------------------------------------------------------------------------
def attach_continued(subjects: list[Subject]) -> list[Subject]:
    """Page de suite (« Fonctionnalités attendues ») : son texte complète le sujet de la page précédente."""
    by_page = {(s.source_file, s.page): s for s in subjects if s.page and not _CONTINUED.match(s.title)}
    out = []
    for s in subjects:
        prev = by_page.get((s.source_file, (s.page or 0) - 1))
        if _CONTINUED.match(s.title) and prev is not None:
            _absorb(prev, s)
        else:
            out.append(s)
    return out


def _absorb(k: Subject, s: Subject) -> None:
    if normalize(s.description)[:200] not in normalize(k.description):
        k.description += "\n" + s.description
    k.requirements = k.requirements or s.requirements
    k.duration = k.duration or s.duration
    k.skills = sorted(set(k.skills) | set(s.skills))
    k.extra_skills = sorted(set(k.extra_skills) | set(s.extra_skills))


def merge_split(subjects: list[Subject]) -> list[Subject]:
    """Même book, même titre : un seul sujet (texte dessiné en double, fiche sur deux pages, ou titre
    cité dans une page de sommaire). Les rubriques, non distinctives, ne sont pas regroupées."""
    groups: dict[tuple, Subject] = {}
    out = []
    for s in subjects:
        if not s.extraction_method.startswith("auto") or not s.source_file or is_bad(s.title) \
                or (getattr(s, "_unsure", False) and not hasattr(s, "_bad_title")):
            out.append(s)
            continue
        k = groups.get((s.source_file, normalize(s.title)))
        if k is None:
            groups[(s.source_file, normalize(s.title))] = s
            out.append(s)
            continue
        if len(s.description) > len(k.description) and abs((s.page or 0) - (k.page or 0)) > 1:
            k.description, k.page = s.description, s.page  # sommaire puis fiche : la fiche
            k.requirements = s.requirements or k.requirements
        _absorb(k, s)
    return out


def drop_non_subjects(subjects: list[Subject]) -> list[Subject]:
    """Pages de candidature, de calendrier ou de couverture prises pour des sujets."""
    def out(s: Subject) -> bool:
        t = normalize(s.title)
        return s.extraction_method.startswith("auto") and (
            bool(_NOT_SUBJECT.match(s.title)) or (len(t) > 5 and (t == normalize(s.company)
                                                  or t in {normalize(s.company) + x for x in (" en", " tunisie")})))
    return [s for s in subjects if not out(s)]


# --- titre du doublon publié par l'agrégateur ------------------------------------------------------
def aggregator_title(title: str, others: list[str], forced: bool = False) -> str:
    """Titre à garder : celui de l'agrégateur si le nôtre est défectueux, trop long, ou s'il n'en est
    que le début (« StockPilot AI » -> « StockPilot AI - Plateforme intelligente de gestion… »)."""
    others = [o for o in others if not is_bad(o)]
    if not others:
        return title
    ws = set(normalize(title).split())
    best = max(others, key=lambda o: len(ws & set(normalize(o).split())))
    if forced or is_bad(title) or len(title) > 170:
        return best
    if len(_words(title)) <= 3 and ws <= set(normalize(best).split()) and len(best) > len(title):
        return best
    return title
