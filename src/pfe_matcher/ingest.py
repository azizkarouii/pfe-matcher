"""Pipeline de collecte : PDF books + pages web collectées -> sujets structurés
-> compétences -> dédoublonnage -> base SQLite + exports CSV/JSONL.

Un fichier déjà traité et inchangé (même SHA-1) n'est pas re-parsé : la
collecte périodique ne coûte presque rien tant qu'aucune source ne change."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pandas as pd

from . import config
from .dedup import deduplicate
from .parsers import parse_book
from .schema import Subject
from .locations import extract_location
from .skills import get_extractor
from .store import Store
from .text_utils import stable_id

log = logging.getLogger(__name__)


LAYOUT_KEYS = ("exclude_pages", "subject_pages")  # indications de mise en page (<book>.meta.json)


def _meta(pdf: Path) -> dict:
    meta = pdf.with_suffix(".meta.json")
    try:
        return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    except ValueError:
        return {}


def sha1_file(path: Path) -> str:
    return hashlib.sha1(path.read_bytes(), usedforsecurity=False).hexdigest()


def book_key_sha(pdf: Path) -> str:
    """SHA-1 du PDF, complété par ses indications de mise en page éventuelles :
    modifier ces indications suffit à faire re-parser le book."""
    sha = sha1_file(pdf)
    meta = pdf.with_suffix(".meta.json")
    if meta.exists():
        try:
            hints = {k: v for k, v in json.loads(meta.read_text(encoding="utf-8")).items() if k in LAYOUT_KEYS}
        except ValueError:
            hints = {}
        if hints:
            sha += "+" + hashlib.sha1(json.dumps(hints, sort_keys=True).encode(), usedforsecurity=False).hexdigest()[:12]
    return sha


_SKILL_CACHE: dict | None = None


def nlp_skills(s: Subject) -> dict | None:
    """Extraction NLP des compétences (config.SKILL_METHOD), mise en cache par contenu."""
    global _SKILL_CACHE
    from .skill_nlp import current_method, extract_skills_nlp, requirement_text
    method = current_method()
    if method == "dict":
        return None
    path = config.PROCESSED / "skill_cache.json"
    if _SKILL_CACHE is None:
        _SKILL_CACHE = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    key = f"{method}|{s.content_hash}"
    if key not in _SKILL_CACHE:
        r = extract_skills_nlp(s.skill_text(), requirement_text(s), method=method)
        _SKILL_CACHE[key] = {"taxonomy": r["taxonomy"], "extra": r["extra"]}
        path.write_text(json.dumps(_SKILL_CACHE, ensure_ascii=False), encoding="utf-8")
    return _SKILL_CACHE[key]


PARSE_CACHE = config.PROCESSED / "parse_cache"


def _parsed_path(key: str, sha: str) -> Path:
    return PARSE_CACHE / (hashlib.sha1(f"{key}|{sha}".encode(), usedforsecurity=False).hexdigest()[:20] + ".json")


def _save_parsed(key: str, sha: str, subs: list[Subject]) -> None:
    """Sujets d'un book analysé, conservés même s'ils sont ensuite écartés comme doublons :
    un book inchangé n'est plus jamais ré-analysé (ni ré-OCRisé)."""
    PARSE_CACHE.mkdir(parents=True, exist_ok=True)
    _parsed_path(key, sha).write_text(json.dumps([s.to_dict() for s in subs], ensure_ascii=False),
                                      encoding="utf-8")


def _load_parsed(key: str, sha: str) -> list[Subject]:
    f = _parsed_path(key, sha)
    if not f.exists():
        return []
    return [Subject.from_dict(d) for d in json.loads(f.read_text(encoding="utf-8"))]


_ENRICH_CACHE: dict | None = None
ENRICH_CACHE_PATH = config.PROCESSED / "enrich_cache.json"


def _enrich_cache() -> dict:
    global _ENRICH_CACHE
    if _ENRICH_CACHE is None:
        _ENRICH_CACHE = json.loads(ENRICH_CACHE_PATH.read_text(encoding="utf-8")) if ENRICH_CACHE_PATH.exists() else {}
    return _ENRICH_CACHE


def _enrich_signature() -> str:
    """Change quand la taxonomie ou la méthode d'extraction change (le cache est alors ignoré)."""
    from .skill_nlp import current_method
    tax = config.TAXONOMY.stat()
    return f"{current_method()}|{tax.st_size}|{int(tax.st_mtime)}"


def enrich(subjects: list[Subject]) -> list[Subject]:
    """Compétences (dictionnaire + NLP) et localisation. Résultat mis en cache par contenu :
    un sujet inchangé n'est pas ré-analysé à la collecte suivante."""
    ext = get_extractor()
    cache, sig = _enrich_cache(), _enrich_signature()
    for s in subjects:
        s.finalize()
        meta_loc = getattr(s, "_meta_location", "")
        ckey = hashlib.sha1(f"{sig}|{s.content_hash}|{s.location}|{meta_loc}".encode(), usedforsecurity=False).hexdigest()[:24]
        if ckey in cache:
            s.skills, s.extra_skills, s.location = cache[ckey]
            continue
        # les compétences explicitement demandées pèsent plus : on les extrait du
        # texte complet (titre + description + exigences + profil)
        s.skills = ext.extract_list(s.skill_text())
        nlp = nlp_skills(s)
        if nlp:  # compétences liées par NLP (+ leurs parents) et hors taxonomie
            s.skills = sorted(set(s.skills) | set(ext.extract_list("; ".join(nlp["taxonomy"]))))
            s.extra_skills = nlp["extra"]
        # localisation : 1) mise en page, normalisée (« El jem ‒ SATE » -> « El Jem ») ;
        # 2) gazetteer sur le texte du sujet ; 3) métadonnées de la source (repli)
        if s.location:
            s.location = extract_location(s.location) or s.location
        else:
            parts = (s.profile, s.description, s.tasks, s.requirements)
            s.location = (extract_location("\n".join(x for x in parts if x))
                          or extract_location(meta_loc) or meta_loc)
        cache[ckey] = [s.skills, s.extra_skills, s.location]
    ENRICH_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return subjects


def apply_meta(subjects: list[Subject], pdf: Path, parser: str) -> None:
    """Complète les sujets d'un book téléchargé avec les métadonnées de sa source
    (fichier <book>.meta.json écrit par le collecteur)."""
    meta_path = pdf.with_suffix(".meta.json")
    if not meta_path.exists():
        return
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    for s in subjects:
        # les parsers génériques déduisent l'entreprise du nom de fichier : la source fait foi
        if meta.get("company") and (parser in ("generic", "ocr") or not s.company):
            s.company = meta["company"]
        s.campaign = s.campaign or meta.get("campaign", "")
        s.source_url = meta.get("source_url", "")
        s._meta_location = meta.get("location", "")  # repli si la page n'indique rien
        s.domain = s.domain or meta.get("domain", "")
        s.apply_contact = s.apply_contact or meta.get("website", "") or meta.get("source_url", "")


def filter_extras(subjects: list[Subject]) -> None:
    """Écarte des compétences hors taxonomie les noms d'entreprises / produits du corpus
    (« TPUB », « AEROLINK », « Weentime ») et les mots génériques (« Technicien », « Technos »)."""
    from .skill_nlp import GENERIC_EXTRA
    from .text_utils import normalize
    names = {normalize(s.company) for s in subjects if s.company}
    for s in subjects:
        own = normalize(f"{s.company} {s.title}")
        s.extra_skills = [e for e in s.extra_skills
                          if normalize(e) not in GENERIC_EXTRA and normalize(e) not in names
                          and not (len(e) > 3 and normalize(e) in own and e.isupper())]


def load_web_subjects() -> list[Subject]:
    """Sujets produits par les collecteurs web (data/raw/web/*.jsonl)."""
    src_loc = {}
    if config.SOURCES.exists():  # localisation déclarée par la source (ex. adresse JSON-LD)
        src_loc = {s["name"]: s.get("location", "") for s in
                   json.loads(config.SOURCES.read_text(encoding="utf-8"))["sources"]}
    out = []
    for f in sorted(config.RAW_WEB.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                s = Subject.from_dict(json.loads(line))
                s.location = s.location or src_loc.get(f.stem, "")
                out.append(s)
    return out


def gather_subjects(store: Store, force: bool = False):
    """Tous les sujets avant dédoublonnage (books + web), le rapport par fichier, les fichiers
    à enregistrer et l'ensemble des sources secondaires (agrégateurs)."""
    all_subjects: list[Subject] = []
    report = {"files": []}
    pending_files = []  # enregistrés seulement après l'écriture en base (cohérence du cache)
    # books déposés à la main (racine) et books téléchargés (web/<source>/)
    for pdf in sorted(config.RAW_BOOKS.rglob("*.pdf")):
        key = pdf.relative_to(config.RAW_BOOKS).as_posix()
        sha = book_key_sha(pdf)
        info =None if force else store.file_info(key)
        unchanged = info is not None and info["sha1"] == sha
        # fichier inchangé : sujets repris du cache d'analyse (y compris ceux écartés comme
        # doublons, absents de la base), sinon de la base ; un book sans sujet n'est pas
        # re-parsé (évite un OCR à chaque collecte)
        cached = (_load_parsed(key, sha) or store.subjects_from_file(key)) if unchanged else []
        if unchanged and (cached or info["n_subjects"] == 0):
            subs = cached
            report["files"].append({"file": key, "parser": "cache", "subjects": len(subs)})
        else:
            try:
                parser, subs = parse_book(pdf)
            except Exception as e:  # PDF corrompu / chiffré : on continue avec les autres
                log.warning("échec du parsing de %s : %s", key, e)
                parser, subs = "erreur", []
            for s in subs:
                s.source_file = key
            apply_meta(subs, pdf, parser)
            subs = enrich(subs)
            _save_parsed(key, sha, subs)
            pending_files.append((key, sha, parser, len(subs)))
            report["files"].append({"file": key, "parser": parser, "subjects": len(subs)})
        prefer = _meta(pdf).get("prefer_source")
        for s in subs:  # book mal extrait : remplacé par la source indiquée si elle publie ses sujets
            s._prefer_source = prefer
        all_subjects.extend(subs)

    web = enrich(load_web_subjects())
    by_src: dict[str, int] = {}
    for s in web:
        by_src[s.source_file] = by_src.get(s.source_file, 0) + 1
    for name, n in sorted(by_src.items()):
        report["files"].append({"file": f"web:{name}", "parser": "html", "subjects": n})
    all_subjects.extend(web)

    all_subjects = clean_titles(all_subjects)
    from .dedup import same_company
    web_companies: dict[str, set[str]] = {}
    for s in web:
        web_companies.setdefault(s.source_file, set()).add(s.company)
    superseded = [s for s in all_subjects if getattr(s, "_prefer_source", None)
                  and any(same_company(s.company, c) for c in web_companies.get(s._prefer_source, ()))]
    if superseded:
        ids = {id(s) for s in superseded}
        all_subjects = [s for s in all_subjects if id(s) not in ids]
        report["superseded"] = len(superseded)
    # agrégateurs (« dedup": "secondary » dans sources.json) : leurs doublons d'un book déjà présent sont écartés
    secondary = frozenset(f"web:{s['name']}" for s in json.loads(config.SOURCES.read_text(encoding="utf-8"))["sources"]
                          if s.get("dedup") == "secondary")
    return all_subjects, report, pending_files, secondary


def clean_titles(subjects: list[Subject]) -> list[Subject]:
    """Titres mal extraits relus, sujets éclatés regroupés, pages hors sujet écartées (titles.py)."""
    from .titles import apply_overrides, attach_continued, drop_non_subjects, merge_split, repair_titles
    out = attach_continued(apply_overrides(drop_non_subjects(subjects)))
    n = repair_titles(out)
    out = drop_non_subjects(merge_split(out))
    log.info("titres corrigés : %d, sujets regroupés ou écartés : %d", n, len(subjects) - len(out))
    return out


def enrich_from_duplicates(unique: list[Subject], removed: list[tuple[str, str]],
                           all_subjects: list[Subject], secondary: frozenset[str]) -> None:
    """La version d'origine est gardée, complétée par ce que seul le doublon de l'agrégateur indique :
    e-mail de candidature, lettre de motivation demandée, et titre si le nôtre est défectueux."""
    from .apply import apply_info
    from .titles import aggregator_title
    by_id: dict[str, list[Subject]] = {}
    for s in all_subjects:
        if s.source in secondary:
            by_id.setdefault(s.id, []).append(s)
    dups: dict[str, list[Subject]] = {}
    for keep_id, rem_id in removed:
        dups.setdefault(keep_id, []).extend(by_id.get(rem_id, []))
    ext = get_extractor()
    for s in unique:
        others = dups.get(s.id, []) if s.source not in secondary else []
        if others:
            infos = [apply_info(o) for o in others]
            s.alt_emails = list(dict.fromkeys(e for i in infos for e in i["emails"]))
            s.alt_cover_letter = any(i["cover_letter"] for i in infos)
            if s.extraction_method.startswith("auto") and not getattr(s, "_fixed", False):
                title = aggregator_title(s.title, [o.title for o in others],
                                         forced=getattr(s, "_unsure", False))
                if title != s.title:
                    s._bad_title, s.title = s.title, title
        if getattr(s, "_bad_title", s.title) != s.title:
            s.skills = sorted(set(s.skills) | set(ext.extract_list(s.title)))
            s.content_hash = stable_id(s.full_text(), n=16)


def run_ingestion(store: Store | None = None, force: bool = False, collected: bool = False) -> dict:
    """`collected` : appelée juste après une collecte web (historique des collectes)."""
    store = store or Store()
    all_subjects, report, pending_files, secondary = gather_subjects(store, force)
    unique, removed = deduplicate(all_subjects, secondary=secondary)
    enrich_from_duplicates(unique, removed, all_subjects, secondary)
    filter_extras(unique)
    new, updated = store.upsert(unique)
    for rec in pending_files:
        store.record_file(*rec)
    gone = store.deactivate_missing({s.id for s in unique})
    store.record_run(len(unique), new, updated, collected)
    export(store)
    report.update(total=len(unique), duplicates_removed=len(removed), new=new,
                  updated=updated, deactivated=gone)
    return report


def export(store: Store) -> None:
    subs = store.subjects()
    with open(config.PROCESSED / "subjects.jsonl", "w", encoding="utf-8") as f:
        for s in subs:
            f.write(json.dumps(s.to_dict(), ensure_ascii=False) + "\n")
    rows = []
    for s in subs:
        d = s.to_dict()
        d["skills"] = "; ".join(s.skills)
        d["specialties"] = "; ".join(s.specialties)
        rows.append(d)
    pd.DataFrame(rows).to_csv(config.PROCESSED / "subjects.csv", index=False, encoding="utf-8-sig")
