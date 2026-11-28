"""Tests hors ligne des collecteurs web (faux client HTTP)."""
import json

import pytest

from pfe_matcher import config
from pfe_matcher.collect import web
from pfe_matcher.collect.pages import jobposting_from_html, sections_page

JOB = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting",
"title":"Stage PFE : Agent IA","datePosted":"2026-10-19","hiringOrganization":{"@type":"Organization","name":"ACME"},
"jobLocation":{"@type":"Place","address":{"addressLocality":"Tunis","addressCountry":"TN"}},
"description":"<p>Mission : construire un agent RAG.</p><p>Technos : Python, LangChain</p>"}</script></head>
<body><h1>Stage PFE : Agent IA</h1></body></html>"""

FICHE = """<html><body><main><h1>Monitoring énergétique</h1><p>Génie Électrique</p><p>·</p><p>Smart Energy</p>
<h2>Contexte</h2><p>Un data center doit mesurer sa consommation.</p>
<h2>Livrables</h2><p>01</p><p>Schéma d'architecture</p><p>Dossier</p><p>Entreprise</p><p>TDC</p>
<h2>Compétences mobilisées</h2><p>IoT, Python</p><h2>Candidater</h2><p>Envoyez votre CV</p></main></body></html>"""

TABLE = """<table><tbody id="pdf-table-body">
<tr><td data-label="Company">Inetum</td><td data-label="Location">Tunis</td><td data-label="Domain">IT</td>
<td data-label="Date Added">26/10/2026</td><td data-label="PDF"><a class="btn-pdf" href="https://f.example/Inetum.pdf">PDF</a></td></tr>
<tr><td data-label="Company">Nexa</td><td data-label="Location">-</td><td data-label="Domain">AI</td>
<td data-label="Date Added">27/10/2026</td><td data-label="PDF"><a class="btn-pdf" href="https://f.example/Nexa.pdf">PDF</a></td></tr>
</tbody></table>"""


class FakeResponse:
    def __init__(self, content: bytes, status=200, headers=None):
        self.content, self.status_code, self.headers = content, status, headers or {}
        self.encoding = "utf-8"
        self.apparent_encoding = "utf-8"

    @property
    def text(self):
        return self.content.decode("utf-8")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeFetcher:
    def __init__(self, pages: dict):
        self.pages, self.calls, self.n_requests = pages, [], 0

    def get(self, url, **kw):
        self.calls.append(url)
        self.n_requests += 1
        return FakeResponse(self.pages[url])


def test_jobposting():
    s = jobposting_from_html(JOB, "u")
    assert s.company == "ACME" and s.title == "Stage PFE : Agent IA"
    assert "Python, LangChain" in s.requirements and s.location == "Tunis, TN"


def test_sections_page():
    s = sections_page(FICHE, "u")
    assert s.title == "Monitoring énergétique" and s.company == "TDC"
    assert s.domain == "Génie Électrique · Smart Energy"
    assert "data center" in s.description and "Schéma" in s.tasks and "Dossier" not in s.tasks
    assert s.requirements == "IoT, Python" and "CV" not in s.description


def test_pdf_index_incremental(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "WEB_BOOKS", tmp_path)
    src = {"name": "t", "url": "https://x.example/pfe", "campaign": "2026-2027",
           "selectors": {"row": "#pdf-table-body tr", "pdf_link": "a.btn-pdf",
                         "fields": {"company": "Company", "location": "Location", "date_added": "Date Added"}}}
    pages = {src["url"]: TABLE.encode(), "https://f.example/Inetum.pdf": b"%PDF-1 a",
             "https://f.example/Nexa.pdf": b"%PDF-1 b"}
    st = {}
    f = FakeFetcher(pages)
    assert "2 nouveau" in web.collect_pdf_index_table(src, st, f)
    meta = json.loads((tmp_path / "t" / "Nexa.meta.json").read_text(encoding="utf-8"))
    assert meta["company"] == "Nexa" and "location" not in meta and meta["campaign"] == "2026-2027"
    # 2e passage : rien de nouveau -> seule la page-index est téléchargée
    f2 = FakeFetcher(pages)
    assert "0 nouveau" in web.collect_pdf_index_table(src, st, f2)
    assert f2.calls == [src["url"]]


def test_sources_config_valid():
    srcs = web.load_sources()
    assert len({s["name"] for s in srcs}) == len(srcs)
    for s in srcs:
        assert s["type"] in web.COLLECTORS
        assert s.get("nature") in ("statique", "periodique")
        if s.get("enabled"):
            assert s.get("tos_checked"), s["name"]
