"""Nettoyage et normalisation de texte."""
from __future__ import annotations

import hashlib
import re
import unicodedata

from unidecode import unidecode

_LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "’": "'", "‘": "'", " ": " ",
              "–": "-", "—": "-", "‒": "-", "‐": "-", "​": ""}

FR_STOPWORDS = set("""
a afin ai aie aient ainsi alors au aucun aupres aussi autre aux avec avoir bien c ca car ce ceci cela celle celles celui
ces cet cette ceux chaque chez ci comme comment d dans de des deja depuis dont du elle elles en encore entre est et etc
etre eu fait faire hors il ils j je jusqu l la le les leur leurs lors lui m ma mais me meme mes moi mon n ne ni nos notre
nous on ont ou par parmi pas pendant peu peut plus pour pourra qu quand que quel quelle quelles quels qui sa sans se ses
si sein selon son sont sous sur ta te tels tes toi ton tous tout toute toutes tres tu un une unes uns vers via vos votre
vous y projet sujet stage stagiaire stagiaires mois permettant mise place cadre objectif solution systeme plateforme
""".split())


# PDF produits par LaTeX : l'accent est un caractère séparé AVANT la lettre
# (« ´ecole », « `a », « ˆo », « ¸c »). On le recompose en lettre accentuée.
_SPACING_ACCENTS = {"´": "́", "`": "̀", "ˆ": "̂", "^": "̂",
                    "¨": "̈", "¸": "̧", "˜": "̃"}
_ACCENT_RE = re.compile(r"([´`ˆ^¨¸˜])([AEIOUCNaeioucn])")


def fix_detached_accents(text: str) -> str:
    def rep(m):
        return unicodedata.normalize("NFC", m.group(2) + _SPACING_ACCENTS[m.group(1)])
    return _ACCENT_RE.sub(rep, text)


def clean_text(text: str) -> str:
    """Corrige ligatures/accents détachés/espaces, recolle les césures et compacte les blancs."""
    for k, v in _LIGATURES.items():
        text = text.replace(k, v)
    text = fix_detached_accents(text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"\s*\n\s*•\s*\n\s*", "\n• ", text)  # puce seule sur sa ligne
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def one_line(text: str) -> str:
    return re.sub(r"\s+", " ", clean_text(text)).strip()


def normalize(text: str) -> str:
    """Minuscules, sans accents, espaces compactés (pour comparaison)."""
    return re.sub(r"\s+", " ", unidecode(text or "").lower()).strip()


def stable_id(*parts: str, n: int = 12) -> str:
    key = "|".join(normalize(p) for p in parts)
    return hashlib.sha1(key.encode("utf-8"), usedforsecurity=False).hexdigest()[:n]


def detect_language(text: str) -> str:
    """Heuristique FR/EN par mots-outils (suffisante pour ce corpus)."""
    t = f" {normalize(text)} "
    fr = sum(t.count(f" {w} ") for w in ("le", "la", "les", "des", "et", "de", "une", "pour", "du"))
    en = sum(t.count(f" {w} ") for w in ("the", "and", "of", "to", "with", "for", "in", "a"))
    return "fr" if fr >= en else "en"


DURATION_RE = re.compile(r"(?i)(\d{1,2})(?:[ \t]*(?:à|a|-|–|/|to)[ \t]*(\d{1,2}))?[ \t]*\n?[ \t]*"
                         r"(mois|months?|semaines|weeks)\b")


def find_duration(text: str) -> str:
    """Première durée du texte, sur une ligne : « 4/6 mois » -> « 4-6 mois »."""
    m = DURATION_RE.search(text or "")
    if not m:
        return ""
    a, b, unit = m.groups()
    return f"{a}-{b} {unit.lower()}" if b else f"{a} {unit.lower()}"
