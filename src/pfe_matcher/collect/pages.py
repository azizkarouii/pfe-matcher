"""Parsers de pages web -> Subject.

- jobposting_from_html : standard schema.org JobPosting (JSON-LD), utilisé par
  la plupart des sites carrières (WordPress, Welcome to the Jungle, etc.).
- sections_page        : fiche découpée en sections <h2> (ex. Nuthora Edu).
- generic_page         : repli : <h1> + texte principal.
"""
from __future__ import annotations

import html as htmlmod
import json
import re

from bs4 import BeautifulSoup, NavigableString

from ..schema import Subject
from ..text_utils import find_duration

SECTION_MAP = {
    "description": ("contexte", "context", "description", "objectif", "objective", "présentation",
                    "presentation", "le projet", "mission"),
    "tasks": ("travaux", "missions", "tâches", "taches", "tasks", "livrables", "deliverables", "étapes",
              "responsabilit", "votre mission", "votre rôle"),
    "requirements": ("compétences", "competences", "skills", "profil", "profile", "technolog", "prérequis",
                     "requirements", "exigences", "technos", "stack"),
}
SKIP_SECTIONS = ("candidater", "autres sujets", "partager", "share", "postuler", "related")
STOP_LINES = {"Dossier", "Référence", "Partager", "Share"}


def _text(node) -> str:
    return re.sub(r"[ \t]+", " ", node.get_text("\n", strip=True)) if node else ""


def _sections(root) -> dict[str, list[str]]:
    """{titre de section (h2/h3) : [lignes]} jusqu'au titre suivant."""
    out: dict[str, list[str]] = {}
    heads = root.find_all(["h2", "h3"])
    for i, h in enumerate(heads):
        nxt = heads[i + 1] if i + 1 < len(heads) else None
        lines = []
        for el in h.next_elements:
            if el is nxt:
                break
            if isinstance(el, NavigableString) and el.parent is not h and el.strip():
                if el.parent.name in ("script", "style"):
                    continue
                if el.strip() in STOP_LINES:  # encadré récapitulatif (pas une section)
                    break
                lines.append(el.strip())
        out[h.get_text(" ", strip=True)] = lines
    return out


def _route(sections: dict[str, list[str]]) -> dict[str, str]:
    fields = {"description": [], "tasks": [], "requirements": []}
    for title, lines in sections.items():
        t = title.lower()
        if any(k in t for k in SKIP_SECTIONS):
            continue
        for field, keys in SECTION_MAP.items():
            if any(k in t for k in keys):
                body = [l for l in lines if not re.fullmatch(r"\d{1,2}", l)]  # numéros « 01 »
                fields[field].append("\n".join(body))
                break
    return {k: "\n".join(v).strip() for k, v in fields.items()}


def sections_page(html: str, url: str) -> Subject | None:
    soup = BeautifulSoup(html, "html.parser")
    root = soup.find("main") or soup.body or soup
    h1 = root.find("h1")
    if not h1:
        return None
    text = _text(root)
    f = _route(_sections(root))
    company = re.search(r"\nEntreprise\n([^\n]{1,60})\n", text)
    deadline = re.search(r"\nCl[ôo]ture\n([^\n]{4,40})\n", text)
    track = re.search(r"\nTrack\n([^\n]{3,60})\n", text)
    # ligne « Génie Électrique · Smart Energy » juste après le titre
    title = h1.get_text(" ", strip=True)
    after = text.split(title, 2)[-1][:400]
    dom = re.search(r"\n([^\n·]{3,50})\n·\n([^\n·]{3,50})\n", after)
    domain = " · ".join(dom.groups()) if dom else (track.group(1) if track else "")
    return Subject(company=company.group(1).strip() if company else "", title=title,
                   description=f["description"], tasks=f["tasks"], requirements=f["requirements"],
                   domain=domain, duration=f"clôture {deadline.group(1)}" if deadline else "")


def generic_page(html: str, url: str) -> Subject | None:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "nav", "header", "footer"]):
        t.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    h1 = root.find("h1") or soup.find("title")
    if not h1:
        return None
    f = _route(_sections(root))
    desc = f["description"] or _text(root)[:4000]
    return Subject(company="", title=h1.get_text(" ", strip=True), description=desc,
                   tasks=f["tasks"], requirements=f["requirements"])


def _iter_jsonld(soup):
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                yield d
                stack.extend(v for k, v in d.items() if k == "@graph")


def _html_to_text(s: str) -> str:
    s = htmlmod.unescape(s or "")
    s = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "• ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n\s*\n+", "\n", htmlmod.unescape(s)).strip()


def published_date(html: str) -> str:
    """Date de publication déclarée par la page (JSON-LD datePosted / datePublished), AAAA-MM-JJ."""
    for d in _iter_jsonld(BeautifulSoup(html, "html.parser")):
        v = d.get("datePosted") or d.get("datePublished")
        if v:
            return str(v)[:10]
    return ""


def jobposting_from_html(html: str, url: str) -> Subject | None:
    soup = BeautifulSoup(html, "html.parser")
    jp = next((d for d in _iter_jsonld(soup) if "JobPosting" in str(d.get("@type"))), None)
    if not jp:
        return generic_page(html, url)
    org = jp.get("hiringOrganization") or {}
    loc = jp.get("jobLocation") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    addr = loc.get("address", {}) if isinstance(loc, dict) else {}
    country = ""
    if isinstance(addr, dict):
        country = addr.get("addressCountry") or ""
        if isinstance(country, dict):
            country = country.get("name", "")
        locality = addr.get("addressLocality") if isinstance(addr.get("addressLocality"), str) else ""
        # code pays ISO -> nom lisible ; pour la Tunisie, la ville suffit (le gazetteer complète)
        cname = COUNTRY_NAMES.get(country.upper(), country) if isinstance(country, str) else ""
        location = ", ".join(x for x in (locality, "" if cname == "Tunisie" and locality else cname) if x)
    else:
        location = str(addr)
    desc = _html_to_text(jp.get("description", ""))
    parts = re.split(r"(?im)^\s*(?:technos?|technologies|comp[ée]tences|profil(?: recherch[ée])?|skills)\s*:?", desc, maxsplit=1)
    s = Subject(
        company=org.get("name", "") if isinstance(org, dict) else str(org),
        title=htmlmod.unescape(jp.get("title", "")),
        description=desc,
        requirements=parts[1].strip() if len(parts) > 1 else "",
        location=location,
        duration=find_duration(desc),
        published=str(jp.get("datePosted") or "")[:10],
    )
    # métadonnées utiles au collecteur (filtre pays, offres expirées) ; non stockées
    s._country = country.upper() if isinstance(country, str) else ""
    s._valid_through = str(jp.get("validThrough") or "")[:10]
    return s


COUNTRY_NAMES = {"TN": "Tunisie", "MA": "Maroc", "FR": "France", "DZ": "Algérie", "DE": "Allemagne",
                 "BE": "Belgique", "CA": "Canada", "SN": "Sénégal", "CI": "Côte d'Ivoire"}


PAGE_PARSERS = {"sections": sections_page, "generic": generic_page, "jobposting": jobposting_from_html}
