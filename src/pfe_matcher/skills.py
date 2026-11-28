"""Extraction de compétences par dictionnaire (taxonomie + alias).

Méthode volontairement transparente : chaque compétence détectée est justifiée
par l'alias trouvé, ce qui sert ensuite à expliquer les scores de matching."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from unidecode import unidecode

from . import config


@dataclass(frozen=True)
class Skill:
    name: str
    category: str
    implies: tuple[str, ...] = ()


class SkillExtractor:
    def __init__(self, taxonomy_path: Path = config.TAXONOMY):
        data = json.loads(Path(taxonomy_path).read_text(encoding="utf-8"))
        self.skills: dict[str, Skill] = {}
        self._patterns: list[tuple[re.Pattern, str, bool]] = []
        for s in data["skills"]:
            self.skills[s["name"]] = Skill(s["name"], s["category"], tuple(s.get("implies", [])))
            for alias in s["aliases"]:
                case_sensitive = alias.startswith("=")
                a = alias[1:] if case_sensitive else unidecode(alias).lower()
                body = re.escape(a).replace(r"\ ", r"[\s\-]+")
                plural = "s?" if len(a) >= 4 and a[-1].isalpha() else ""
                if len(a) <= 2:  # alias très courts (R, Go, AI...) : frontières strictes (« R&D »)
                    pat = rf"(?<![A-Za-z0-9&'/\-]){body}(?![A-Za-z0-9+#&'/\-])"
                else:
                    pat = rf"(?<![A-Za-z0-9]){body}{plural}(?![A-Za-z0-9+#])"
                self._patterns.append((re.compile(pat), s["name"], case_sensitive))
        # alias longs d'abord : « react native » avant « react »
        self._patterns.sort(key=lambda p: -len(p[0].pattern))

    def category(self, name: str) -> str:
        return self.skills[name].category if name in self.skills else "Autre"

    def extract(self, text: str, with_implied: bool = True) -> dict[str, str]:
        """Retourne {compétence: alias trouvé}. Les compétences impliquées sont
        marquées « (implicite) »."""
        if not text:
            return {}
        raw = unidecode(text)
        low = raw.lower()
        found: dict[str, str] = {}
        consumed: list[tuple[int, int]] = []
        for pat, name, cs in self._patterns:
            for m in pat.finditer(raw if cs else low):
                span = m.span()
                # un alias déjà couvert par un alias plus long d'une AUTRE compétence est ignoré
                # (ex. « react » dans « react native »)
                # (même portée exacte autorisée : « c/c++ » -> C et C++)
                if any(a <= span[0] and span[1] <= b and (a, b) != span for a, b, n in consumed if n != name):
                    continue
                consumed.append((*span, name))
                found.setdefault(name, m.group(0))
        if with_implied:
            for name in list(found):
                for parent in self.skills[name].implies:
                    found.setdefault(parent, "(implicite)")
        return found

    def extract_list(self, text: str, with_implied: bool = True) -> list[str]:
        return sorted(self.extract(text, with_implied))


@lru_cache(maxsize=1)
def get_extractor() -> SkillExtractor:
    return SkillExtractor()
