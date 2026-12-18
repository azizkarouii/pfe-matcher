"""Collecte web *autorisée* et incrémentale de sujets PFE.

Une source n'est collectée que si :
  1. `enabled: true` dans data/sources/sources.json ;
  2. `tos_checked: true` — conditions d'utilisation vérifiées (aucune clause
     n'interdit la collecte automatisée) ;
  3. le robots.txt autorise chaque URL pour notre User-Agent.
Requêtes espacées (`delay_s`), User-Agent explicite, aucune API privée ni
authentification. Un état (data/sources/state.json) mémorise ce qui a déjà été
vu : à chaque passage, seuls les éléments nouveaux ou modifiés sont téléchargés.

Types de source
  pdf_url            un PFE book en ligne (statique)            -> data/raw/pfebooks/web/<source>/
  pdf_index_table    une page-index de PFE books (tableau)      -> data/raw/pfebooks/web/<source>/
  html_catalog       un catalogue de sujets + fiches détaillées -> data/raw/web/<source>.jsonl
  jobposting_sitemap un site carrières (sitemap + JSON-LD JobPosting) -> data/raw/web/<source>.jsonl
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests

from .. import config
from ..schema import Subject
from .pages import PAGE_PARSERS, jobposting_from_html, published_date

log = logging.getLogger(__name__)
USER_AGENT = "PFE-Matcher/0.1 (projet academique NLP; collecte respectueuse)"
STATE_PATH = config.DATA / "sources" / "state.json"
WEB_BOOKS = config.RAW_BOOKS / "web"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- configuration & état ------------------------------------------------------------
def load_sources() -> list[dict]:
    return json.loads(config.SOURCES.read_text(encoding="utf-8"))["sources"]


def load_state() -> dict:
    return json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}


def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


# --- HTTP poli ---------------------------------------------------------------------------------------
class Fetcher:
    def __init__(self, delay_s: float = 3.0):
        self.delay_s = delay_s
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last = 0.0
        self.n_requests = 0

    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.session.get(base + "/robots.txt", timeout=(10, 20))
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except requests.RequestException:
                rp.parse([])
            self._robots[base] = rp
        return self._robots[base].can_fetch(USER_AGENT, url)

    def get(self, url: str, **kw) -> requests.Response:
        if not self.allowed(url):
            raise PermissionError(f"interdit par robots.txt : {url}")
        wait = self.delay_s - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        r = self.session.get(url, timeout=(10, 60), **kw)  # (connexion, lecture)
        self._last = time.time()
        self.n_requests += 1
        return r


def _html(r: requests.Response) -> str:
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r.text


def _safe_name(s: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", s).strip()[:150]


def _save_pdf(source: dict, url: str, content: bytes, meta: dict) -> Path:
    folder = WEB_BOOKS / source["name"]
    folder.mkdir(parents=True, exist_ok=True)
    name = _safe_name(unquote(Path(urlparse(url).path).name)) or "book.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    path = folder / name
    path.write_bytes(content)
    meta_path = path.with_suffix(".meta.json")
    kept = {}  # indications de mise en page ajoutées à la main : conservées au re-téléchargement
    if meta_path.exists():
        try:
            kept = {k: v for k, v in json.loads(meta_path.read_text(encoding="utf-8")).items()
                    if k in ("exclude_pages", "subject_pages", "prefer_source")}
        except ValueError:
            pass
    meta = {"source": source["name"], "source_url": url, "fetched_at": now(),
            "campaign": source.get("campaign", ""), **{k: v for k, v in meta.items() if v}, **kept}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


# --- collecteurs ----------------------------------------------------------------------------
def collect_pdf_url(src: dict, st: dict, f: Fetcher) -> str:
    headers = {}
    if st.get("etag"):
        headers["If-None-Match"] = st["etag"]
    if st.get("last_modified"):
        headers["If-Modified-Since"] = st["last_modified"]
    r = f.get(src["url"], headers=headers)
    if r.status_code == 304:
        st["checked"] = now()
        return "inchangé (304)"
    r.raise_for_status()
    if not r.content.startswith(b"%PDF"):
        return "erreur : la réponse n'est pas un PDF"
    sha = hashlib.sha1(r.content, usedforsecurity=False).hexdigest()
    st.update(etag=r.headers.get("ETag", ""), last_modified=r.headers.get("Last-Modified", ""), checked=now())
    if st.get("sha1") == sha:  # serveur sans requêtes conditionnelles : on compare le contenu
        return "inchangé (contenu identique)"
    path = _save_pdf(src, src["url"], r.content, {"company": src.get("company", "")})
    st["sha1"] = sha
    return f"téléchargé -> {path.name}"


def collect_pdf_index_table(src: dict, st: dict, f: Fetcher) -> str:
    """Page listant des PFE books dans un tableau HTML (une ligne = un book).
    Les cellules sont repérées par leur attribut (`data-label` par défaut)."""
    from bs4 import BeautifulSoup

    sel = src.get("selectors", {})
    soup = BeautifulSoup(_html(f.get(src["url"])), "html.parser")
    rows = soup.select(sel.get("row", "tbody tr"))
    label_attr = sel.get("label_attr", "data-label")
    seen = st.setdefault("books", {})
    new, listed = [], 0
    for row in rows:
        cells = {c.get(label_attr, ""): c for c in row.find_all("td")}
        link = row.select_one(sel.get("pdf_link", "a[href$='.pdf']"))
        if not link:
            continue
        listed += 1
        url = urljoin(src["url"], link["href"])
        meta = {k: cells[lbl].get_text(" ", strip=True) for k, lbl in sel.get("fields", {}).items() if lbl in cells}
        meta = {k: v for k, v in meta.items() if v and v != "-"}
        if "company" in meta:  # badge « New » collé au nom dans la cellule
            meta["company"] = re.sub(r"\s+New$", "", meta["company"])
        key = meta.get("date_added", "")
        if url in seen and seen[url].get("key") == key:
            continue
        r = f.get(url)
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            log.warning("PDF ignoré (%s) : %s", r.status_code, url)
            continue
        _save_pdf(src, url, r.content, meta)
        seen[url] = {"key": key, "fetched_at": now(), "company": meta.get("company", "")}
        new.append(meta.get("company", url))
    st["checked"] = now()
    return f"{listed} books listés, {len(new)} nouveau(x)/modifié(s)" + (f" : {', '.join(new)}" if new else "")


def _write_jsonl(src: dict, subjects: dict[str, dict]) -> Path:
    out = config.RAW_WEB / f"{src['name']}.jsonl"
    with open(out, "w", encoding="utf-8") as fh:
        for d in subjects.values():
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    return out


def _load_jsonl(src: dict) -> dict[str, dict]:
    path = config.RAW_WEB / f"{src['name']}.jsonl"
    if not path.exists():
        return {}
    items = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return {d["source_url"]: d for d in items}


def _finish_subject(src: dict, s: Subject, url: str) -> dict:
    s.source = f"web:{src['name']}"
    s.source_file = src["name"]
    s.source_url = url
    s.apply_contact = s.apply_contact or url
    s.campaign = s.campaign or src.get("campaign", "")
    s.company = s.company or src.get("company", "")
    s.location = s.location or src.get("location", "")
    s.extraction_method = "html"
    return s.to_dict()


def collect_html_catalog(src: dict, st: dict, f: Fetcher) -> str:
    """Catalogue -> liens vers des fiches (motif `link_pattern`) -> parser de page."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(_html(f.get(src["url"])), "html.parser")
    pat = re.compile(src["link_pattern"])
    links = []
    for a in soup.find_all("a", href=True):
        u = urljoin(src["url"], a["href"]).split("#")[0]
        if pat.search(urlparse(u).path) and u not in links:
            links.append(u)
    parse = PAGE_PARSERS[src.get("page_parser", "generic")]
    old = _load_jsonl(src)
    current: dict[str, dict] = {}
    n_new = 0
    limit = src.get("max_new_per_run", 500)
    for u in links:
        if u in old:
            current[u] = old[u]
            continue
        if n_new >= limit:
            continue
        try:
            html = _html(f.get(u))
        except requests.RequestException as e:
            log.warning("fiche ignorée pour ce passage (%s) : %s", e.__class__.__name__, u)
            if u in old:
                current[u] = old[u]
            continue
        s = parse(html, u)
        if s:
            s.published = s.published or published_date(html)
            current[u] = _finish_subject(src, s, u)
            n_new += 1
    _write_jsonl(src, current)
    st["checked"] = now()
    removed = len(set(old) - set(links))
    return f"{len(links)} fiches listées, {n_new} nouvelle(s), {removed} retirée(s)"


_LOC_RE = re.compile(r"<loc>\s*([^<]+?)\s*</loc>(?:\s*<lastmod>\s*([^<]+?)\s*</lastmod>)?")


def _sitemap_entries(src: dict, f: Fetcher) -> dict[str, str]:
    """URL -> lastmod. Un index de sitemaps (<sitemapindex>) est suivi : seuls les sitemaps
    dont l'adresse correspond à `sitemap_pattern` sont lus (nouveaux sitemaps pris en compte)."""
    pat = re.compile(src.get("url_pattern", r"(?i)pfe|stage|intern|sujet"))
    sm_pat = re.compile(src.get("sitemap_pattern", r"."))
    entries: dict[str, str] = {}
    todo, seen = list(src["sitemaps"]), set()
    while todo:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        xml = _html(f.get(sm))
        if "<sitemapindex" in xml:
            todo += [loc for loc, _ in _LOC_RE.findall(xml) if sm_pat.search(loc)]
            continue
        for loc, lastmod in _LOC_RE.findall(xml):
            if pat.search(loc):
                entries[loc] = lastmod
    return entries


def collect_jobposting_sitemap(src: dict, st: dict, f: Fetcher) -> str:
    """Sitemap(s) d'offres -> URLs filtrées (`url_pattern`) -> JSON-LD JobPosting.
    La date <lastmod> évite de re-télécharger les offres inchangées. Options :
    `countries` (codes pays gardés, ex. ["TN"]), `max_new_per_run` (plafond de pages
    téléchargées par passage : le rattrapage initial s'étale sur plusieurs collectes)."""
    entries = _sitemap_entries(src, f)
    old = _load_jsonl(src)
    lastmods = st.setdefault("lastmod", {})
    skipped = st.setdefault("skipped", {})  # hors pays / expirées : non re-téléchargées si inchangées
    countries = {c.upper() for c in src.get("countries", [])}
    limit = src.get("max_new_per_run", 10_000)
    today = now()[:10]
    current, n_new, n_skip, n_fetch = {}, 0, 0, 0
    for u, lm in entries.items():
        if u in old and lastmods.get(u) == lm:
            current[u] = old[u]
            continue
        if skipped.get(u) == lm:
            continue
        if n_fetch >= limit:
            if u in old:  # modifiée mais plafond atteint : on garde l'ancienne version
                current[u] = old[u]
            continue
        n_fetch += 1
        try:
            s = jobposting_from_html(_html(f.get(u)), u)
        except requests.RequestException as e:  # page en échec (réseau, veille) : reprise au passage suivant
            log.warning("offre ignorée pour ce passage (%s) : %s", e.__class__.__name__, u)
            if u in old:
                current[u] = old[u]
            continue
        if not s:
            continue
        country = getattr(s, "_country", "")
        expired = getattr(s, "_valid_through", "") and s._valid_through < today
        if (countries and country and country not in countries) or expired:
            skipped[u] = lm
            n_skip += 1
            continue
        current[u] = _finish_subject(src, s, u)
        lastmods[u] = lm
        n_new += 1
    _write_jsonl(src, current)
    st["checked"] = now()
    pending = sum(1 for u, lm in entries.items()
                  if not (u in current and lastmods.get(u) == lm)
                  and skipped.get(u) != lm)
    msg = f"{len(entries)} offres PFE dans le sitemap, {n_new} nouvelle(s)/modifiée(s), " \
          f"{len(set(old) - set(entries))} retirée(s)"
    if n_skip:
        msg += f", {n_skip} ignorée(s) (hors pays ou expirées)"
    if pending:
        msg += f", {pending} restant à collecter aux prochains passages"
    return msg


COLLECTORS = {"pdf_url": collect_pdf_url, "pdf_index_table": collect_pdf_index_table,
              "html_catalog": collect_html_catalog, "jobposting_sitemap": collect_jobposting_sitemap}


def collect_all(only: list[str] | None = None) -> list[dict]:
    state = load_state()
    report = []
    for src in load_sources():
        if only and src["name"] not in only:
            continue
        entry = {"source": src["name"], "type": src["type"]}
        if not src.get("enabled"):
            entry["status"] = "désactivée"
        elif not src.get("tos_checked"):
            entry["status"] = "ignorée : conditions d'utilisation non vérifiées (tos_checked=false)"
        else:
            f = Fetcher(src.get("delay_s", 3))
            st = state.setdefault(src["name"], {})
            try:
                entry["status"] = COLLECTORS[src["type"]](src, st, f)
            except PermissionError as e:
                entry["status"] = f"ignorée : {e}"
            except Exception as e:  # une source en échec ne bloque pas les autres
                log.exception("source %s", src["name"])
                entry["status"] = f"erreur : {e}"
            entry["requests"] = f.n_requests
            save_state(state)
        report.append(entry)
    return report
