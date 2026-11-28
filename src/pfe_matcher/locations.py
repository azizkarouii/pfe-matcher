"""Extraction de la localisation d'un sujet (gazetteer).

Priorité : 1) lignes introduites par « Lieu / Localisation / Location / Site / Basé à » ;
2) texte complet. On renvoie les lieux dans l'ordre d'apparition (au plus 3), et le
mode de travail (télétravail / hybride) s'il est mentionné."""
from __future__ import annotations

import re

from unidecode import unidecode

# nom canonique -> variantes (sans accents, minuscules)
PLACES = {
    # Grand Tunis et zones d'activité
    "Tunis": ["tunis"], "Ariana": ["ariana"], "Ben Arous": ["ben arous"], "La Manouba": ["manouba"],
    "Tunis (Lac)": ["les berges du lac", "berges du lac", "lac 1", "lac 2", "lac i", "lac ii", "le lac"],
    "Charguia": ["charguia"], "El Ghazala": ["el ghazala", "technopole el ghazala", "ghazala"],
    "La Marsa": ["la marsa"], "Mégrine": ["megrine"], "Soliman": ["soliman"],
    # autres gouvernorats / villes
    "Sousse": ["sousse"], "Monastir": ["monastir"], "Mahdia": ["mahdia"], "Sfax": ["sfax"],
    "Nabeul": ["nabeul"], "Hammamet": ["hammamet"], "Bizerte": ["bizerte"], "Béja": ["beja"],
    "Jendouba": ["jendouba"], "Le Kef": ["le kef", "el kef"], "Siliana": ["siliana"],
    "Zaghouan": ["zaghouan"], "Kairouan": ["kairouan"], "Kasserine": ["kasserine"],
    "Sidi Bouzid": ["sidi bouzid"], "Gafsa": ["gafsa"], "Tozeur": ["tozeur"], "Kébili": ["kebili"],
    "Gabès": ["gabes"], "Médenine": ["medenine"], "Djerba": ["djerba"], "Tataouine": ["tataouine"],
    "El Jem": ["el jem", "eljem"], "Jemmal": ["jemmal"], "Msaken": ["msaken"],
    "Enfidha": ["enfidha"],
    # étranger (books « international »)
    "France": ["france"], "Paris": ["paris"], "Lyon": ["lyon"], "Toulouse": ["toulouse"],
    "Bordeaux": ["bordeaux"], "Allemagne": ["allemagne", "germany"], "Maroc": ["maroc", "morocco"],
    "Casablanca": ["casablanca"],
}
MODES = {"Télétravail": ["teletravail", "remote", "remotely", "a distance", "full remote"],
         "Hybride": ["hybride", "hybrid"]}
COUNTRY = ["tunisie", "tunisia"]
LABEL = re.compile(r"(?im)^\s*(?:lieu|localisation|location|site|bas[ée]e? [àa]|lieu du stage|ville)\s*[:\-–]?\s*(.+)$")


def _compile(variants: list[str]) -> re.Pattern | None:
    if not variants:
        return None
    return re.compile(r"(?<![a-z])(" + "|".join(re.escape(v) for v in variants) + r")(?![a-z])")


_PLACE_RE = [(name, p) for name, v in PLACES.items() if (p := _compile(v))]
_MODE_RE = [(name, _compile(v)) for name, v in MODES.items()]
_COUNTRY_RE = _compile(COUNTRY)


def _find(text: str) -> list[str]:
    low = unidecode(text).lower()
    hits = []
    for name, pat in _PLACE_RE:
        m = pat.search(low)
        if m:
            hits.append((m.start(), name))
    names = [n for _, n in sorted(hits)]
    if "Tunis (Lac)" in names and "Tunis" in names:
        names.remove("Tunis")
    return names[:3]


def extract_location(text: str) -> str:
    if not text:
        return ""
    labelled = " ".join(m.group(1) for m in LABEL.finditer(text))
    places = _find(labelled) or _find(text)
    low = unidecode(text).lower()
    modes = [name for name, pat in _MODE_RE if pat.search(low)]
    if not places and _COUNTRY_RE.search(low) and modes:
        places = ["Tunisie"]
    return ", ".join(places + modes)
