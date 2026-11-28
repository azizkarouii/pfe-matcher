"""Tests du parser automatique (books à mise en page inconnue)."""
from pfe_matcher.parsers.auto import MARKER, NOT_SUBJECT_TITLE, AutoParser, cue_families, unspace
from pfe_matcher.parsers.base import Line


def L(text, size=10, x=50, y=100, w=300):
    return Line(text, size, False, x, y, x + w, y + size)


def test_unspace():
    assert unspace("P R O B L É M AT I Q U E") == "PROBLÉMATIQUE"
    assert unspace("O B J E C T I F S  &  F O N C T I O N S") == "OBJECTIFS & FONCTIONS"
    assert unspace("Développement d'une application web") == "Développement d'une application web"


def test_markers():
    for t in ["Sujet n°01 : Mise en place", "SUJET 03", "Project 9", "PFE 04 — MQ Radar",
              "RÉFÉRENCE: REF BE 1", "Réf : M08_2026", "SUBJECT 2 : DATA FABRIC"]:
        assert MARKER.match(t), t
    assert not MARKER.match("Projet de fin d'études")


def test_not_subject_titles():
    for t in ["Qui sommes-nous ?", "How to Apply", "Pourquoi faire votre PFE chez nous", "WHO ARE WE"]:
        assert NOT_SUBJECT_TITLE.match(t), t
    assert not NOT_SUBJECT_TITLE.match("Plateforme de supervision proactive")


def test_cues():
    assert cue_families("Contexte ... Compétences : Python ... Durée : 6 mois") == {"contexte", "competences", "modalites"}


def test_split_columns():
    """4 sujets côte à côte (marqueurs alignés) -> 4 sujets, titres dans la bonne colonne."""
    lines = []
    for i in range(4):
        x = 100 + 300 * i
        lines += [L(f"Sujet 0{i + 1}", 40, x, 100, 150), L(f"Titre numéro {i + 1} du sujet", 24, x - 10, 160, 200),
                  L("Description du projet avec un peu de texte pour le corps " * 3, 12, x, 220, 250)]
    subs = AutoParser()._split_markers(type("P", (), {"name": "x.pdf"})(), 1, lines,
                                       [l for l in lines if MARKER.match(l.text)], False)
    assert [s.title for s in subs] == [f"Titre numéro {i} du sujet" for i in range(1, 5)]
