"""Dédoublonnage : noms d'entreprise, règles, priorité à la source d'origine, appariement sémantique."""
import numpy as np

from pfe_matcher import dedup
from pfe_matcher.dedup import bad_title, deduplicate, duplicate_reason, same_company
from pfe_matcher.schema import Subject

AGG = frozenset({"web:pfebooks_stages"})


def subj(company, title, desc="", source="pfebook:auto", source_file="book.pdf", campaign="2026-2027"):
    s = Subject(company=company, title=title, description=desc, source=source,
                source_file=source_file, campaign=campaign)
    s.finalize()
    return s


def agg(company, title, desc=""):
    return subj(company, title, desc, source="web:pfebooks_stages", source_file="pfebooks_stages")


def test_same_company_variants_and_acronyms():
    assert same_company("Telnet", "TELNET Holding")
    assert same_company("ATS Digital", "ATS - Digital Dev")
    assert same_company("IID", "International Information Developments")
    assert not same_company("VINCI Construction Centre-Est", "VINCI Construction Sud-Ouest")
    assert not same_company("EY Tunisie", "Orange Tunisie")


def test_rules():
    desc = "Concevoir une plateforme de suivi des stages avec Angular et Spring Boot. " * 5
    a = subj("Acme", "Plateforme de suivi des stages", desc)
    b = subj("ACME SA", "Plateforme de suivi des stages", desc, source_file="autre.pdf")
    assert duplicate_reason(a, b) == "titre+description"
    # même titre, description reformulée : doublon seulement face à l'agrégateur
    c = subj("Acme", "Plateforme de suivi des stages", "Texte entièrement différent.", source_file="x.pdf")
    d = agg("Acme", "Plateforme de suivi des stages", "Reformulation par le site agrégateur.")
    assert duplicate_reason(c, d, secondary=AGG) == "titre (agrégateur)"
    assert duplicate_reason(c, d) is None
    # même source, variantes d'un même sujet (site, profil) : distinctes malgré l'introduction commune
    intro = "Le Groupe propose un sujet multi-sites (code SCM-01) sur le lean management. " * 4
    t1 = agg("SFBT", "Lean Management de la chaîne logistique (Tunis)", intro)
    t2 = agg("SFBT", "Lean Management de la chaîne logistique (Sfax)", intro)
    assert duplicate_reason(t1, t2, secondary=AGG) is None
    # même source, même titre, références différentes
    p1 = agg("PwC", "Modernisation Nintex", "Sous la référence TAC-DIG002/27. " + intro)
    p2 = agg("PwC", "Modernisation Nintex", "Sous la référence TAC-DIG003/27. " + intro)
    assert duplicate_reason(p1, p2, secondary=AGG) is None
    # même fichier : deux sujets au titre proche restent distincts
    e = subj("Acme", "Data Engineer", "Pipeline Spark.")
    f = subj("Acme", "Data Engineer", "Tableau de bord Power BI.")
    assert duplicate_reason(e, f, secondary=AGG) is None


def test_original_kept_over_aggregator():
    book = subj("Acme", "Plateforme de suivi des stages", "court")  # moins riche que l'agrégateur
    web = agg("Acme", "Plateforme de suivi des stages", "description beaucoup plus longue " * 20)
    reasons = {}
    kept, removed = deduplicate([web, book], secondary=AGG, reasons=reasons)
    assert [s.source for s in kept] == ["pfebook:auto"]
    assert removed == [(book.id, web.id)] and reasons[web.id] == "titre (agrégateur)"


def test_bad_title():
    for t in ["DIRECTION MARKETING REF 16", "Description du sujet", "Cycle ingénieur : Data engineering",
              "ESP32, MQTT, Python", "MEDIA & ENERGY-14.", "d'une part, optimiser"]:
        assert bad_title(t), t
    for t in ["Data Engineer", "TELECOM-01 : Wi-Fi Mesh", "PFE Track 01 - Data Scientist"]:
        assert not bad_title(t), t


def test_semantic_one_to_one(monkeypatch):
    """Appariement un à un : chaque offre reformulée est rapprochée de SON sujet d'origine,
    et une offre sans équivalent (vecteur orthogonal) est gardée."""
    vec = {"coach": [1, 0, 0], "usine": [0, 1, 0], "nouveau": [0, 0, 1]}

    def fake(texts):
        out = []
        for t in texts:
            low = t.lower()
            key = next((k for k in vec if k in low), "nouveau")
            out.append(np.array(vec[key], dtype=np.float32))
        return np.stack(out)
    monkeypatch.setattr(dedup, "encode_cached", fake)
    orig = [subj("Singleton", "Un coach personnel IA."), subj("Singleton", "Une usine à applications.")]
    web = [agg("Singleton", "Coach IA pour le sport - Singleton"),
           agg("Singleton", "Usine à applications mobiles - Singleton"),
           agg("Singleton", "Sujet inédit - Singleton")]
    reasons = {}
    kept, _ = deduplicate(orig + web, secondary=AGG, reasons=reasons)
    titles = sorted(s.title for s in kept)
    assert titles == sorted([orig[0].title, orig[1].title, web[2].title])
    assert reasons[web[0].id] == "sémantique (agrégateur écarté)"
