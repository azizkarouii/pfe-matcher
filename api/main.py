"""API REST du système (consommée par le front Angular dans front/).
Lancer :  uvicorn api.main:app --reload      Docs : http://127.0.0.1:8000/docs"""
from __future__ import annotations

import json
from collections import Counter
from typing import Literal

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from pfe_matcher import config
from pfe_matcher.cv_parser import parse_cv
from pfe_matcher.ingest import run_ingestion
from pfe_matcher.matching import recommend
from pfe_matcher.schema import Subject
from pfe_matcher.store import Store
from pfe_matcher.text_utils import normalize

app = FastAPI(title="PFE Matcher", version="0.2.0",
              description="Détection et recommandation de sujets de PFE à partir d'un CV.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
                   allow_methods=["*"], allow_headers=["*"])
store = Store()
Method = Literal["exact", "tfidf", "embedding", "hybrid"]
LIGHT = ("id", "company", "title", "campaign", "published", "domain", "location", "duration", "skills", "extra_skills", "source",
         "source_url", "source_file", "page", "extraction_method", "apply_contact")


def _filter(subs: list[Subject], campaign: str = "", company: str = "", skill: str = "", q: str = "",
            source: str = "", skill_mode: str = "all") -> list[Subject]:
    """`skill` : une ou plusieurs compétences séparées par « | » ; `skill_mode` : « all » (le sujet
    les demande toutes) ou « any » (au moins une)."""
    wanted = [k for k in skill.split("|") if k]
    out = []
    for s in subs:
        if wanted:
            hits = sum(k in s.skills for k in wanted)
            if hits == 0 or (skill_mode != "any" and hits < len(wanted)):
                continue
        if campaign and s.campaign != campaign:
            continue
        if company and normalize(company) != normalize(s.company):
            continue
        if source and not s.source.startswith(source):
            continue
        if q and normalize(q) not in normalize(f"{s.title} {s.company} {s.description} {' '.join(s.skills)} {' '.join(s.extra_skills)}"):
            continue
        out.append(s)
    return out


@app.get("/health")
def health():
    return {"status": "ok", "subjects": len(store.subjects())}


@app.get("/meta")
def meta():
    """Valeurs disponibles pour les filtres du front."""
    subs = store.subjects()
    return {
        "total": len(subs),
        "campaigns": sorted({s.campaign for s in subs if s.campaign}, reverse=True),
        "companies": [{"name": c, "count": n} for c, n in Counter(s.company for s in subs).most_common()],
        "skills": [{"name": k, "count": n} for k, n in Counter(k for s in subs for k in s.skills).most_common()],
        "sources": [{"name": k, "count": n} for k, n in Counter(s.source.split(":")[0] for s in subs).most_common()],
        "by_campaign": Counter(s.campaign or "—" for s in subs),
    }


_apply_cache: dict[tuple[str, str], tuple[str, bool]] = {}


def _apply_of(s: Subject) -> tuple[str, bool]:
    """(mode de candidature, lettre de motivation demandée), mis en cache par version du sujet."""
    from pfe_matcher.apply import apply_info
    key = (s.id, s.content_hash + s.apply_contact)
    if key not in _apply_cache:
        i = apply_info(s)
        _apply_cache[key] = (i["mode"], i["cover_letter"])
    return _apply_cache[key]


def _last_collect() -> tuple[str | None, set[str]]:
    """Date et sujets de la dernière intégration ayant apporté des sujets nouveaux."""
    for r in store.runs(50):
        ids = json.loads(r["new_ids"] or "[]")
        if ids:
            return r["ts"], set(ids)
    return None, set()


@app.get("/subjects")
def list_subjects(q: str = "", company: str = "", skill: str = "", skill_mode: str = "all", campaign: str = "",
                  source: str = "", added: str = "", apply: str = "", cover: bool = False,
                  offset: int = 0, limit: int = 25, sort: str = "company"):
    """`added` : « last » (dernière collecte avec nouveautés) ou « 7d », « 30d »… (ajoutés depuis N jours).
    `apply` : « email » (candidature par e-mail), « site » (site ou formulaire de l'entreprise),
    « offre » (via la page de l'offre / sans contact). `cover` : lettre de motivation demandée.
    `sort` : company, title, campaign, skills, added, published (préfixe « - » = décroissant ;
    les sujets sans date de publication restent en fin de liste)."""
    subs = _filter(store.subjects(), campaign, company, skill, q, source, skill_mode)
    if added == "last":
        ids = _last_collect()[1]
        subs = [s for s in subs if s.id in ids]
    elif added.endswith("d") and added[:-1].isdigit():
        from datetime import datetime, timedelta, timezone
        since = (datetime.now(timezone.utc) - timedelta(days=int(added[:-1]))).isoformat()
        subs = [s for s in subs if getattr(s, "first_seen", "") >= since]
    if apply:
        modes = {"site": ("site", "formulaire")}.get(apply, (apply,))
        subs = [s for s in subs if _apply_of(s)[0] in modes]
    if cover:
        subs = [s for s in subs if _apply_of(s)[1]]
    key = {"company": lambda s: (s.company.lower(), s.title.lower()), "title": lambda s: s.title.lower(),
           "campaign": lambda s: s.campaign, "skills": lambda s: -len(s.skills),
           "added": lambda s: getattr(s, "first_seen", "")}.get(sort.lstrip("-"))
    if sort.lstrip("-") == "published":
        dated = sorted((s for s in subs if s.published), key=lambda s: s.published, reverse=sort.startswith("-"))
        subs = dated + [s for s in subs if not s.published]
    elif key:
        subs.sort(key=key, reverse=sort.startswith("-"))
    items = [{k: s.to_dict()[k] for k in LIGHT} | {"first_seen": getattr(s, "first_seen", None)}
             | dict(zip(("apply_mode", "cover_letter"), _apply_of(s)))
             for s in subs[offset:offset + limit]]
    return {"total": len(subs), "items": items}


@app.get("/subjects/{sid}")
def get_subject(sid: str):
    s = store.get(sid)
    if not s:
        raise HTTPException(404, "Sujet introuvable")
    return s.to_dict() | {"first_seen": store.first_seen_map().get(sid)}


# Les routes de calcul (analyse de CV, recommandation) sont synchrones : FastAPI les exécute
# dans un pool de threads, ce qui laisse la boucle d'événements libre pour les autres requêtes.
@app.post("/cv/analyze")
def analyze_cv(file: UploadFile = File(...)):
    cv = parse_cv(data=file.file.read(), filename=file.filename)
    d = cv.to_dict()
    d.pop("text")
    return d


@app.post("/recommend")
def recommend_endpoint(file: UploadFile = File(...), method: Method = Form("hybrid"),
                       top_k: int = Form(20), campaign: str = Form("2026-2027")):
    cv = parse_cv(data=file.file.read(), filename=file.filename)
    subs = _filter(store.subjects(), campaign=campaign)
    if not subs:
        raise HTTPException(409, "Aucun sujet pour cette campagne : lancer POST /ingest")
    results = recommend(cv, subs, method=method, top_k=top_k)
    seen = store.first_seen_map()
    for r in results:  # date de première détection -> pastille « Nouveau » dans le front
        r["subject"]["first_seen"] = seen.get(r["subject"]["id"], "")
    return {"cv": {"name": cv.name, "skills": cv.skills, "demonstrated": cv.demonstrated_skills,
                   "sections": list(cv.sections), "structured": cv.structured,
                   "extra": cv.extra_skills},
            "method": method, "campaign": campaign, "n_subjects": len(subs), "results": results}


@app.get("/subjects/{sid}/apply")
def apply_mode(sid: str):
    """Mode de candidature (formulaire / site / e-mail / offre) déterminé par règles."""
    from pfe_matcher.apply import apply_info
    s = store.get(sid)
    if not s:
        raise HTTPException(404, "Sujet introuvable")
    return apply_info(s) | {"llm_configured": bool(config.GEMINI_API_KEY), "provider": config.LLM_PROVIDER}


_profile_cache: dict = {}


def _profile_cv():
    """CV du profil (data/raw/cvs), analysé une seule fois tant que le fichier ne change pas."""
    from pfe_matcher.notify import profile_cvs
    paths = profile_cvs()
    if not paths:
        return None
    p = paths[0]
    key = (str(p), p.stat().st_mtime)
    if _profile_cache.get("key") != key:
        _profile_cache.update(key=key, cv=parse_cv(p))
    return _profile_cache["cv"]


@app.post("/subjects/{sid}/mail")
def generate_mail_endpoint(sid: str, file: UploadFile | None = File(None),
                           provider: Literal["", "gemini", "ollama"] = Form("")):
    """E-mail de candidature (destinataire, objet, corps) rédigé par un LLM à partir de l'offre et
    du CV envoyé (ou, à défaut, du CV du profil dans data/raw/cvs). Rien n'est envoyé : le front
    affiche le brouillon, à relire avant de l'ouvrir dans la messagerie."""
    from pfe_matcher.apply import LLMError, generate_mail
    s = store.get(sid)
    if not s:
        raise HTTPException(404, "Sujet introuvable")
    cv = parse_cv(data=file.file.read(), filename=file.filename) if file else _profile_cv()
    if cv is None:
        raise HTTPException(409, "Aucun CV : en joindre un ou en placer un dans data/raw/cvs")
    try:
        return generate_mail(s, cv, provider or None)
    except LLMError as e:
        raise HTTPException(503, f"Génération impossible : {e}")


@app.post("/ingest")
def ingest(force: bool = False):
    r = run_ingestion(store, force=force)
    return {k: (len(v) if isinstance(v, list) and k in ("new", "updated") else v) for k, v in r.items()}


@app.get("/new")
def new_subjects(since: str):
    """Sujets apparus depuis `since` (ISO 8601, ex. 2026-11-01T00:00:00+00:00)."""
    return [{k: s.to_dict()[k] for k in LIGHT} for s in store.new_since(since)]


@app.get("/runs")
def runs(limit: int = 20):
    out = store.runs(limit)
    for r in out:
        r["new_ids"] = json.loads(r["new_ids"] or "[]")
    return out


@app.get("/sources")
def sources():
    """Sources configurées + état de la dernière collecte."""
    from pfe_matcher.collect.web import load_sources, load_state
    state = load_state()
    subs = store.subjects()
    def key(s):
        return s.source_file.split("/")[1] if s.source_file.startswith("web/") else s.source_file
    counts = Counter(key(s) for s in subs)
    # nouveaux sujets apportés par chaque source lors de la dernière collecte
    last = store.runs(1)
    last_ids = set(json.loads(last[0]["new_ids"] or "[]")) if last else set()
    new_counts = Counter(key(s) for s in subs if s.id in last_ids)
    out = []
    for src in load_sources():
        st = state.get(src["name"], {})
        out.append({k: src.get(k) for k in ("name", "label", "type", "nature", "enabled", "tos_checked", "url",
                                            "campaign", "verification")}
                   | {"url": src.get("url") or (src.get("sitemaps") or [""])[0],
                      "checked": st.get("checked"), "subjects": counts.get(src["name"], 0),
                      "last_new": new_counts.get(src["name"], 0)})
    return out


@app.get("/evaluation")
def evaluation():
    path = config.RESULTS / "ranking_metrics.csv"
    if not path.exists():
        return {"available": False}
    df = pd.read_csv(path).rename(columns={"Unnamed: 0": "method"})
    per_cv = config.RESULTS / "ranking_metrics_per_cv.csv"
    report = (config.RESULTS / "report.md").read_text(encoding="utf-8") if (config.RESULTS / "report.md").exists() else ""
    return {"available": True, "methods": df.round(4).to_dict(orient="records"),
            "per_cv": pd.read_csv(per_cv).round(4).to_dict(orient="records") if per_cv.exists() else [],
            "report": report}


def _link_subjects(lots: list[dict]) -> list[dict]:
    """Relie chaque sujet notifié à la base (bouton « Postuler ») : `subject_id` et `active`.
    Les notifications de l'ancien format n'ont pas d'identifiant, et un sujet a pu être remplacé
    depuis : on retrouve alors le sujet actif de même entreprise et même titre."""
    subs = store.subjects()
    active = {s.id for s in subs}
    by_key = {s.key(): s.id for s in subs}
    for lot in lots:
        for b in lot["batches"]:
            for it in b["items"]:
                sid = it.get("subject_id", "")
                if sid not in active:
                    sid = by_key.get(normalize(f"{it['company']} {it['title']}"), sid)
                it["subject_id"], it["active"] = sid, sid in active
    return lots


@app.get("/notifications")
def notifications(limit: int = 20):
    """Lots de notifications (les plus récents d'abord) + état de la configuration e-mail."""
    from pfe_matcher.notify import email_settings, list_notifications, profile_cvs
    cfg = email_settings()
    to = cfg.get("to", "")
    masked = (to[:2] + "***" + to[to.find("@"):]) if "@" in to else ""
    return {"email_configured": bool(cfg.get("smtp_host") and to), "email_to": masked,
            "profiles": [p.stem for p in profile_cvs()], "items": _link_subjects(list_notifications(limit))}
