"""Écart de métier : déclasse un sujet dont le titre annonce un autre métier que celui du CV.

Un sujet de prospection commerciale chez un éditeur d'ERP partage des mots avec un CV
d'informatique (« ERP », « Odoo ») sans être du même métier. Les scores de compétences et de
sens ne le voient pas. La règle est volontairement étroite : elle ne lit que le titre, ignore
les titres qui parlent de développer un logiciel, et ne s'applique pas si le CV porte une
trace du métier."""
from __future__ import annotations

import re

from ..cv_parser import CVProfile
from ..schema import Subject
from ..text_utils import normalize

FACTOR = 0.6  # le score final est multiplié par ce facteur

# métier : (titre du sujet, traces dans le CV), sur du texte normalisé (minuscules, sans accents)
FAMILIES = {
    "commercial": (
        r"\bprospection\b|\bcommercial terrain\b|\bbusiness dev|\bsales\b|\bdeveloppement (commercial|des affaires)\b"
        r"|\bcharge\(?e?\)? (d affaires|commercial)|\btechnico commercial|\blancement commercial\b",
        r"\bprospection\b|\bcommerciale?\b|\bbusiness dev|\bsales\b|\bnegociation"),
    "graphisme et communication": (
        r"\bgraphic design|\bgraphiste\b|\bbrand design|\bdirection artistique\b|\bmotion design|\bcommunity manage"
        r"|\bsocial media manag|\bcontent creat|\bcreation de contenu|\bmarketing digital\b|\bdigital marketing\b",
        r"\bgraphi(sme|ste|c)\b|\bphotoshop\b|\billustrator\b|\bmarketing\b|\bcommunity manage|\bmotion design"),
    "mécanique": (
        r"\bdispositif mecanique\b|\bconception mecanique\b|\bgenie mecanique\b|\businage\b|\bfraisage\b|\btournees fraisees\b",
        r"\bmecanique\b|\bmecatroni|\bcatia\b|\bsolidworks\b|\bcao\b|\businage\b"),
}
_SOFTWARE = re.compile(r"\b(plateforme|platform|application|app|logiciel|software|web|agents?|chatbot|assistant|ia|ai"
                       r"|crm|erp|saas|site|intelligent|intelligente|machine learning|dashboard|analytics|insights"
                       r"|solution|outils?|electronique)\b")
_COMPILED = {k: (re.compile(t), re.compile(c)) for k, (t, c) in FAMILIES.items()}


def factors(cv: CVProfile, subjects: list[Subject]) -> list[float]:
    return [FACTOR if mismatch(cv, s) else 1.0 for s in subjects]


def _flat(text: str) -> str:
    return re.sub(r"[^a-z0-9()+#]+", " ", normalize(text))


def family(s: Subject) -> str | None:
    """Métier non logiciel annoncé par le titre, ou None."""
    title = _flat(s.title)
    if _SOFTWARE.search(title):
        return None
    return next((k for k, (t, _) in _COMPILED.items() if t.search(title)), None)


def mismatch(cv: CVProfile, s: Subject) -> str | None:
    """Métier du sujet s'il est absent du CV, sinon None."""
    k = family(s)
    return k if k and not _COMPILED[k][1].search(_flat(cv.text)) else None
