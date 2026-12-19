"""Écart de métier : seuls les titres d'un autre métier, absent du CV, sont déclassés."""
import pytest

from pfe_matcher.cv_parser import CVProfile
from pfe_matcher.matching.profession import FACTOR, factors, mismatch
from pfe_matcher.schema import Subject

IT = CVProfile(name="it", text="Ingénieur IA : Python, Odoo, FastAPI", skills=["Python", "ERP"])


def subj(title):
    return Subject(company="ACME", title=title, skills=["ERP"]).finalize()


@pytest.mark.parametrize("title, job", [
    ("Prospection Commerciale & Développement des Affaires", "commercial"),
    ("Graphic Designer & Brand Designer B2B", "graphisme et communication"),
    ("Conception mécanique de la sphère et choix des matériaux", "mécanique"),
])
def test_other_profession(title, job):
    assert mismatch(IT, subj(title)) == job


@pytest.mark.parametrize("title", [
    "Plateforme web de gestion commerciale et de facturation",
    "Agent IA de prospection commerciale",
    "Sales Predictive Analytics",
    "Développement d'un module ERP",
])
def test_software_about_another_profession_is_kept(title):
    assert mismatch(IT, subj(title)) is None


def test_cv_with_the_profession_is_not_penalised():
    sales = CVProfile(name="s", text="Stage : prospection et négociation", skills=[])
    s = subj("Prospection Commerciale")
    assert factors(sales, [s]) == [1.0] and factors(IT, [s]) == [FACTOR]
