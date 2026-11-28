"""Extraction de compétences « dictionnaire + NLP ».

Le dictionnaire (skills.py) est précis mais ne voit que les compétences de la taxonomie.
On lui ajoute deux méthodes apprises, comparées dans evaluation/skills_nlp.py :

1. Liaison sémantique (embeddings) — les termes candidats (lignes « technologies /
   compétences » découpées) absents du dictionnaire sont rapprochés de la compétence la
   plus proche de la taxonomie (Sentence Transformers multilingue, cosinus >= tau). Un
   terme sans voisin assez proche mais d'allure technique (« LangGraph », « n8n »,
   « ESP32 ») est conservé comme compétence hors taxonomie.
2. Reconnaissance d'entités zero-shot (GLiNER multilingue) — le modèle repère dans tout
   le texte les entités « technologie / langage / outil / compétence technique » ; chaque
   entité est ensuite liée comme en 1.

Sortie : compétences de la taxonomie (dictionnaire + liées) et compétences hors taxonomie."""
from __future__ import annotations

import json
import re
from functools import lru_cache

import numpy as np

from . import config
from .skills import get_extractor
from .text_utils import FR_STOPWORDS, normalize

TAU = 0.80            # seuil de liaison sémantique (fixé a priori, sensibilité étudiée à part)
GLINER_MODEL = "urchade/gliner_multi-v2.1"
GLINER_LABELS = ["technologie", "langage de programmation", "framework", "outil logiciel",
                 "compétence technique", "méthode"]
GLINER_THRESHOLD = 0.45

LEAD = re.compile(r"(?i)^\s*(?:bonne |solide |forte )?(?:ma[iî]trise|connaissances?|exp[ée]rience|comp[ée]tences?|"
                  r"notions?|bases?|familiarit[ée]|proficiency|knowledge|experience|expertise|familiarity|skills?|"
                  r"understanding|strong|good|basic|bonus|ou|or|et|and|avec|with|en|in|of|de|des|du|d'|"
                  r"technolog\w*|environnement|stack|outils?|tools?|langages?|frameworks?)\b[\s:]*")
SPLIT = re.compile(r"[,;/•|\n()·+]|\s(?:et|and|ou|or)\s|\s[-–]\s")
EN_STOP = {"the", "and", "or", "with", "of", "for", "in", "a", "an", "to", "on", "as", "is", "be", "using",
           "knowledge", "experience", "strong", "good", "skills", "ability", "tools", "etc"}
STOP = FR_STOPWORDS | EN_STOP | {"etc", "optionnel", "optional", "requis", "souhaite", "plus", "atout", "bonus",
                                 "niveau", "level", "avance", "intermediaire", "basics", "base"}


RARE_ZIPF = 4.0   # fréquence lexicale (échelle Zipf, wordfreq) : >= 4 = mot courant de la langue


def word_zipf(word: str) -> float:
    from wordfreq import zipf_frequency
    w = word.lower().strip(".,;:()'’")
    return max(zipf_frequency(w, "en"), zipf_frequency(w, "fr"))


def is_rare(term: str) -> bool:
    """Le terme contient au moins un mot peu fréquent dans la langue (≈ terme technique) :
    « RobotFramework », « containerized » oui ; « management system », « test » non."""
    return any(word_zipf(w) < RARE_ZIPF for w in re.findall(r"[A-Za-zÀ-ÿ][\w.+#-]*", term))


def is_acronym(term: str) -> bool:
    """Sigle court (BI, EHS, POO, ADAS) : embedding peu fiable, jamais lié."""
    t = term.strip()
    return bool(re.fullmatch(r"[A-Z0-9][A-Z0-9&.-]{1,4}", t))


def looks_technical(term: str) -> bool:
    """Allure de nom de technologie (casse interne, chiffres, . # +, ou nom propre rare)."""
    t = term.strip()
    if not 2 <= len(t) <= 30 or len(t.split()) > 3:
        return False
    if re.search(r"[a-z][A-Z]|[A-Za-z]\d|\d[A-Za-z]|\.[a-z]|[#+]", t):   # LangGraph, ESP32, n8n, Next.js, C#
        return True
    if is_acronym(t):
        return normalize(t) not in STOP
    return bool(re.fullmatch(r"[A-Z][\w-]{2,}(?:\s[A-Z][\w-]+)?", t)) and is_rare(t)


def candidates(text: str) -> list[str]:
    """Termes candidats (1-4 mots) issus d'un texte de type « technologies / compétences »."""
    out = []
    for part in SPLIT.split(text or ""):
        p = part.strip(" .:-–*\t")
        prev = None
        while p and p != prev:   # retire « Connaissance de », « Experience with »...
            prev, p = p, LEAD.sub("", p).strip(" .:-–")
        words = p.split()
        if not words or len(words) > 4 or len(p) < 2:
            continue
        if all(normalize(w) in STOP for w in words) or re.fullmatch(r"[\d\s%.,]+", p):
            continue
        out.append(p)
    seen, uniq = set(), []
    for c in out:
        k = normalize(c)
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


class SkillLinker:
    """Liaison terme -> compétence de la taxonomie par similarité d'embeddings."""

    def __init__(self):
        from .matching.rankers import embed
        ext = get_extractor()
        data = json.loads(config.TAXONOMY.read_text(encoding="utf-8"))
        self.labels, texts = [], []
        for s in data["skills"]:
            for a in [s["name"]] + [x.lstrip("=") for x in s["aliases"]]:
                self.labels.append(s["name"])
                texts.append(a)
        self._embed = embed
        self.matrix = embed(texts)
        self.ext = ext
        self._cache: dict[str, tuple[str, float]] = {}

    def link(self, terms: list[str]) -> list[tuple[str, str, float]]:
        """[(terme, compétence la plus proche, similarité)]"""
        todo = [t for t in terms if normalize(t) not in self._cache]
        if todo:
            sims = self._embed(todo) @ self.matrix.T
            for t, row in zip(todo, sims):
                j = int(np.argmax(row))
                self._cache[normalize(t)] = (self.labels[j], float(row[j]))
        return [(t, *self._cache[normalize(t)]) for t in terms]


@lru_cache(maxsize=1)
def get_linker() -> SkillLinker:
    return SkillLinker()


@lru_cache(maxsize=1)
def get_gliner():
    from gliner import GLiNER
    local = config.DATA / "models" / "gliner_multi-v2.1"   # copie locale (téléchargée une fois)
    return GLiNER.from_pretrained(str(local) if (local / "pytorch_model.bin").exists() else GLINER_MODEL)


def gliner_terms(text: str, threshold: float = GLINER_THRESHOLD) -> list[str]:
    """Entités « technologie / compétence » repérées par GLiNER (texte découpé en morceaux)."""
    model = get_gliner()
    words = (text or "").split()
    chunks = [" ".join(words[i:i + 220]) for i in range(0, len(words), 200)] or [""]
    terms = []
    for ch in chunks:
        if ch.strip():
            terms += [e["text"] for e in model.predict_entities(ch, GLINER_LABELS, threshold=threshold)]
    return candidates("\n".join(terms))


def requirement_text(s) -> str:
    """Texte des exigences : champ requirements + lignes « Technologies / Compétences » du texte."""
    lines = [s.requirements]
    tech = re.compile(r"(?i)technolog|comp[ée]tences|skills|stack|outils|tools|environnement|technos?\b|pr[ée]requis")
    for line in (s.description or "").splitlines() + (s.tasks or "").splitlines():
        if tech.search(line):   # seulement les lignes d'exigences, pas les tâches (« Develop », « Design »)
            lines.append(line)
    return "\n".join(x for x in lines if x)


def extract_skills_nlp(text_all: str, text_req: str, method: str = "dict+emb", tau: float = TAU) -> dict:
    """method : "dict" | "dict+emb" | "dict+gliner" | "dict+gliner+emb".
    Retourne {"taxonomy": [...], "linked": {terme: compétence}, "extra": [...]}."""
    ext = get_extractor()
    base = set(ext.extract_list(text_all, with_implied=False))
    if method == "dict":
        return {"taxonomy": sorted(base), "linked": {}, "extra": []}
    terms = []
    if "emb" in method:
        terms += candidates(text_req)
    if "gliner" in method:
        terms += gliner_terms(text_all)
    # termes déjà couverts par le dictionnaire : inutile de les lier
    fresh = [t for t in dict.fromkeys(terms) if not ext.extract_list(t, with_implied=False)]
    linked, extra = {}, []
    # filtre linguistique : on ne lie que des termes contenant un mot rare (≈ technique) ;
    # les sigles courts ne sont jamais liés (embedding peu fiable), au mieux gardés hors taxonomie
    to_link = [t for t in fresh if not is_acronym(t) and is_rare(t)]
    if to_link:
        for term, skill, sim in get_linker().link(to_link):
            if sim >= tau:
                linked[term] = skill
            elif looks_technical(term):
                extra.append(term)
    extra += [t for t in fresh if is_acronym(t) and looks_technical(t)]
    taxonomy = base | set(linked.values())
    uniq = {normalize(e): e.strip() for e in extra}
    return {"taxonomy": sorted(taxonomy), "linked": linked, "extra": sorted(uniq.values(), key=str.lower)}


def gliner_available() -> bool:
    """GLiNER installé et ses poids présents localement (data/models/)."""
    try:
        import gliner  # noqa: F401
    except ImportError:
        return False
    w = config.DATA / "models" / "gliner_multi-v2.1" / "pytorch_model.bin"
    return w.exists() and w.stat().st_size > 1_000_000_000


def current_method() -> str:
    """Méthode effective (résout « auto »)."""
    m = config.SKILL_METHOD
    if m == "auto":
        return "dict+gliner" if gliner_available() else "dict+emb"
    return m


# Termes hors taxonomie à écarter : mots génériques (profil, rubriques) ; les noms
# d'entreprises / produits internes du corpus sont écartés dans ingest.filter_extras().
GENERIC_EXTRA = {"technicien", "technicienne", "creativite", "technos", "techno", "api", "apis", "internship",
                 "coding", "stage", "stagiaire", "ingenieur", "engineer", "developpeur", "developer", "net",
                 "it", "ia", "ai", "web", "data", "mobile", "cloud", "pfe", "bac", "master", "licence",
                 # fragments de sigles composés déjà couverts par la taxonomie (« CI/CD », « 2D/3D »)
                 "ci", "cd", "2d", "3d", "ui", "ux",
                 # établissements (listes « Établissements : ENIT, INSAT... »)
                 "enit", "insat", "esprit", "ensi", "isi", "iset", "fst", "supcom", "sup'com", "ihec", "isg",
                 "essect", "tek-up", "istic", "isamm", "enis", "eniso", "enig", "enim", "intes"}
