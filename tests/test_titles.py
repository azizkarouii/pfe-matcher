"""Réparation des titres, regroupement des sujets éclatés et reprise des infos d'un doublon."""
from pfe_matcher.apply import apply_info
from pfe_matcher.ingest import enrich_from_duplicates
from pfe_matcher.parsers.base import Line
from pfe_matcher.schema import Subject
from pfe_matcher.titles import (aggregator_title, attach_continued, drop_non_subjects, is_bad, merge_split, refine)


def L(text, size, y, x=50, bold=False):
    return Line(text, size, bold, x, y, x + 6 * len(text), y + size)


BODY = [L("Le candidat devra analyser le besoin puis développer une solution complète.", 10, 300 + 14 * i) for i in range(6)]


def S(title, company="ACME", page=1, desc="", **kw):
    return Subject(company=company, title=title, description=desc or f"Description de {title}", page=page,
                   source=kw.pop("source", "pfebook:auto"), source_file="b.pdf", extraction_method="auto", **kw).finalize()


def test_defauts_reconnus():
    for t in ("Département Projets", "1-2 Trainees", "TELECOM-01.", "Le contexte", "DE4À6MOIS", "#MATCHING",
              "après sertissage", "Digitalisation du système de management de la", "ÉQUIPE : SI"):
        assert is_bad(t), t
    for t in ("SmartWarehouse 360", "StockPilot AI", "Direction assistée par vision pour véhicule", "eWS : digitalisation"):
        assert not is_bad(t), t


def test_libelle_sujet():
    lines = [L("Direction de la minoterie", 30, 20), L("Sujet :", 14, 80, bold=True),
             L("Étude des diagrammes de mouture du blé dur et du", 14, 100), L("blé tendre", 14, 118)] + BODY
    assert refine(lines, "Direction de la minoterie", set())[0] == "Étude des diagrammes de mouture du blé dur et du blé tendre"


def test_code_suivi_du_titre():
    lines = [L("TELECOM-01.", 20, 50), L("Intelligent Gateway Monitoring Platform", 20, 50, x=200)] + BODY
    assert refine(lines, "TELECOM-01.", set()) == ("Intelligent Gateway Monitoring Platform", "code")


def test_titre_coupe_complete_par_le_haut():
    lines = [L("Système automatisé de contrôle par vision des vis", 18, 60), L("après sertissage", 18, 80)] + BODY
    assert refine(lines, "après sertissage", set())[0] == "Système automatisé de contrôle par vision des vis après sertissage"


def test_texte_dessine_en_double():
    one = [L("Sujet 01 : Optimisation des flux dans", 16, 50), L("la zone Warehouse", 16, 70)]
    assert refine(one * 3 + BODY, "Optimisation des flux dans", set())[0] == "Optimisation des flux dans la zone Warehouse"


def test_rubrique_repetee_ignoree():
    lines = [L("FONCTIONNEL", 22, 40), L("SUPPLY CHAIN TUNISIE", 20, 90), L("Migration d'un reporting financier", 16, 140)] + BODY
    assert refine(lines, "FONCTIONNEL", {"fonctionnel", "supply chain tunisie"})[0] == "Migration d'un reporting financier"


def test_page_de_suite_et_regroupement():
    subs = attach_continued([S("Agent vocal IA", page=1, desc="contexte"), S("Fonctionnalités attendues", page=2, desc="journal des appels")])
    assert len(subs) == 1 and "journal des appels" in subs[0].description
    a, b = S("Plateforme de santé", page=3, desc="partie une"), S("Plateforme de santé", page=4, desc="partie deux")
    ident = a.id
    out = merge_split([a, b])
    assert [s.id for s in out] == [ident] and "partie deux" in out[0].description


def test_pages_hors_sujet():
    assert [s.title for s in drop_non_subjects([S("Je postule"), S("ACME Group", company="ACME Group"), S("Détection de fraude")])] == ["Détection de fraude"]


def test_titre_de_l_agregateur():
    assert aggregator_title("StockPilot AI", ["StockPilot AI - Gestion des stocks"]) == "StockPilot AI - Gestion des stocks"
    assert aggregator_title("Détection de fraude bancaire par IA", ["Fraude et IA"]) == "Détection de fraude bancaire par IA"
    assert aggregator_title("pour CloudFirst", ["Architecture Zero Trust pour CloudFirst"]) == "Architecture Zero Trust pour CloudFirst"


def test_contact_repris_du_doublon():
    keep = S("Détection de fraude", desc="Texte du book")
    dup = S("Fraude", desc="Envoyez votre CV et une lettre de motivation à rh@acme.tn", source="web:agg")
    enrich_from_duplicates([keep], [(keep.id, dup.id)], [keep, dup], frozenset({"web:agg"}))
    i = apply_info(keep)
    assert i["mode"] == "email" and i["email"] == "rh@acme.tn" and i["cover_letter"]
    # une adresse indiquée par l'offre d'origine reste prioritaire
    own = S("Autre", desc="Contact : pfe@acme.tn")
    enrich_from_duplicates([own], [(own.id, dup.id)], [own, dup], frozenset({"web:agg"}))
    assert apply_info(own)["email"] == "pfe@acme.tn"
