import math
from pathlib import Path

import pytest

from pfe_matcher import config
from pfe_matcher.cv_parser import parse_cv, split_sections
from pfe_matcher.dedup import deduplicate
from pfe_matcher.evaluation.metrics import extraction_scores, ndcg_at_k, precision_at_k, recall_at_k
from pfe_matcher.schema import Subject
from pfe_matcher.skills import get_extractor


# --- extraction de compétences ------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("Python, FastAPI, PostgreSQL, JWT, Docker, CI/CD", {"Python", "FastAPI", "PostgreSQL", "Authentification", "Docker", "CI/CD"}),
    ("Experience in React Native or other mobile frameworks", {"React Native", "Développement mobile"}),
    ("C#, .NET 8 et C++", {"C#", ".NET", "C++"}),
    ("Proficiency in Python or R for data analysis", {"Python", "R", "Analyse de données"}),
])
def test_extract_skills(text, expected):
    assert expected <= set(get_extractor().extract_list(text, with_implied=False))


@pytest.mark.parametrize("text,forbidden", [
    ("React Native", "React"),                 # alias plus long prioritaire
    ("Javascript", "Java"),                    # frontières de mots
    ("R&D et recherche", "R"),
    ("CAN 2025 (Coupe d'Afrique)", "CAN/LIN"),
    ("recommandations de traitement", "Systèmes de recommandation"),
    ("mes projets", "Production"),
])
def test_no_false_positive(text, forbidden):
    assert forbidden not in get_extractor().extract_list(text, with_implied=False)


def test_implied_skills():
    assert "Deep Learning" in get_extractor().extract_list("PyTorch")


# --- métriques ----------------------------------------------------------------
def test_ranking_metrics():
    ranked = ["a", "b", "c", "d"]
    rel = {"a": 2, "c": 1, "e": 2}
    assert precision_at_k(ranked, rel, 2) == 0.5
    assert recall_at_k(ranked, rel, 4) == pytest.approx(2 / 3)
    assert ndcg_at_k(["a", "e", "c"], rel, 3) == pytest.approx(1.0)
    assert 0 < ndcg_at_k(ranked, rel, 3) < 1
    assert math.isnan(recall_at_k(ranked, {}, 3))


def test_extraction_scores():
    s = extraction_scores([({"a", "b"}, {"a", "c"})])
    assert s["micro"]["precision"] == 0.5 and s["micro"]["recall"] == 0.5


# --- dédoublonnage ---------------------------------------------------------------
def test_dedup_near_duplicate():
    # même sujet publié dans deux books (sources différentes)
    a = Subject(company="X", title="Prevention of Ergonomic Risks", description="Reduce MSD risk in plant",
                source_file="book_2026.pdf").finalize()
    b = Subject(company="X", title="Prevention of Ergonomic Risks in the plant",
                description="Reduce MSD risk in plant", source_file="book_2027.pdf").finalize()
    c = Subject(company="Y", title="Prevention of Ergonomic Risks", description="Reduce MSD risk in plant").finalize()
    kept, removed = deduplicate([a, b, c])
    assert len(kept) == 2 and len(removed) == 1


# --- CV ----------------------------------------------------------------------------
def test_cv_sections():
    text = "Jean\nFormation\nIngénieur\nProjets\nChatbot avec LangChain\nCompétences\nPython, Docker"
    secs = split_sections(text)
    assert {"formation", "projets", "competences"} <= set(secs)


def test_cv_demonstrated(tmp_path: Path):
    p = tmp_path / "cv.txt"
    p.write_text("Projets\nChatbot RAG avec LangChain\nCompétences\nPython, Docker", encoding="utf-8")
    cv = parse_cv(p)
    assert "LangChain" in cv.demonstrated_skills and "Docker" not in cv.demonstrated_skills


# --- parsers (sur les vrais books, s'ils sont présents) -----------------------------
BOOKS = {"PFE BOOK CAPGEMINI.pdf": 62, "PFE BOOK DRÄXLMAIER Group.pdf": 48,
         "PFE BOOK E-Tafakna.pdf": 8, "PFE BOOK Tradrly.pdf": 6, "PFE BOOK SOFRECOM.pdf": 0}


@pytest.mark.parametrize("name,n", BOOKS.items())
def test_book_parsers(name, n):
    from pfe_matcher.parsers import parse_book
    path = config.RAW_BOOKS / name
    if not path.exists():
        pytest.skip("book absent")
    _, subs = parse_book(path)
    assert len(subs) == n
    for s in subs:
        assert len(s.title) > 3
        assert s.description or s.requirements


# --- structuration du CV --------------------------------------------------------
def test_cv_structure():
    from pfe_matcher.cv_structure import structure_cv
    st = structure_cv({
        "formation": "École Polytechnique de Sousse\n2025 – Présent\nDiplôme d'Ingénieur en Data Science",
        "experience": "Stage d'été 2025 - Startup IA : chatbot RAG avec LangChain.",
        "projets": "PROJETS ACADÉMIQUES\nPFE — Groupe Sindibad\n2024 (5 mois)\nPlateforme web Angular.\n"
                   "PneumoCheck — Diagnostic par IA\nApplication Flutter et FastAPI.",
    })
    edu = st["education"][0]
    assert edu["school"].startswith("École") and edu["start"] == "2025" and edu["end"] == "présent"
    exp = {e["company"]: e for e in st["experience"]}
    assert exp["Startup IA"]["start"] == "2025" and exp["Groupe Sindibad"]["duration"] == "5 mois"
    assert [p["title"] for p in st["projects"]] == ["PneumoCheck — Diagnostic par IA"]


def test_location_gazetteer():
    from pfe_matcher.locations import extract_location
    assert extract_location("Lieu : Tunis, Les Berges du Lac — télétravail possible") == "Tunis (Lac), Télétravail"
    assert extract_location("jurisprudence tunisienne") == ""


# --- extraction NLP des compétences (sans modèle : filtres et candidats) -----------
def test_skill_candidates_and_filters():
    from pfe_matcher.skill_nlp import candidates, is_acronym, is_rare, looks_technical
    c = candidates("Connaissance de LangGraph, Terraform ; Experience with NVIDIA Jetson et n8n")
    assert {"LangGraph", "Terraform", "NVIDIA Jetson", "n8n"} <= set(c)
    assert looks_technical("LangGraph") and looks_technical("ESP32") and looks_technical("n8n")
    assert not looks_technical("Develop") and not looks_technical("Design")
    assert is_rare("RobotFramework") and not is_rare("management system")
    assert is_acronym("BI") and not is_acronym("Python")


def test_duration_normalisation():
    from pfe_matcher.text_utils import find_duration
    assert find_duration("Durée : 4/6 mois") == "4-6 mois"
    assert find_duration("Duration:\n6 months\n31") == "6 months"
    assert find_duration("Bac +5\n6 \nmois") == "6 mois"
