"""Schéma commun d'un sujet de PFE, quel que soit le format source."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

from .text_utils import detect_language, normalize, one_line, stable_id


@dataclass
class Subject:
    company: str
    title: str
    description: str = ""
    tasks: str = ""
    requirements: str = ""          # compétences / technologies demandées (texte brut)
    profile: str = ""
    specialties: list[str] = field(default_factory=list)
    duration: str = ""
    nb_interns: Optional[int] = None
    location: str = ""
    department: str = ""
    domain: str = ""
    apply_contact: str = ""
    alt_emails: list[str] = field(default_factory=list)  # e-mails donnés par les doublons écartés
    alt_cover_letter: bool = False  # lettre de motivation demandée dans un doublon écarté
    campaign: str = ""              # campagne PFE, ex. « 2026-2027 »
    published: str = ""             # date de publication à la source (AAAA-MM-JJ), si elle la donne
    source_url: str = ""            # URL d'origine (PDF ou page web)
    source: str = ""                # nom de la source (book, site...)
    source_file: str = ""
    page: Optional[int] = None
    extraction_method: str = "layout"   # layout | ocr | html | manual
    skills: list[str] = field(default_factory=list)   # rempli par skills.py
    extra_skills: list[str] = field(default_factory=list)  # hors taxonomie (skill_nlp.py)
    language: str = ""
    id: str = ""
    content_hash: str = ""

    def full_text(self) -> str:
        parts = [self.title, self.description, self.tasks, self.requirements, self.profile,
                 " ".join(self.specialties), self.domain]
        return "\n".join(p for p in parts if p)

    def skill_text(self) -> str:
        """Texte servant à l'extraction de compétences. Le domaine (trop général) n'est
        utilisé que si le sujet se réduit à un titre (cas des books OCR)."""
        parts = [self.title, self.description, self.tasks, self.requirements, self.profile]
        if not (self.description or self.requirements):
            parts.append(self.domain)
        return "\n".join(p for p in parts if p)

    def finalize(self) -> "Subject":
        self.title = one_line(self.title)
        self.description = self.description.strip()
        # entreprise + titre + début de description : deux sujets homonymes d'une
        # même entreprise (sites différents) restent distincts
        self.id = stable_id(self.company, self.title, self.description[:300])
        self.content_hash = stable_id(self.full_text(), n=16)
        if not self.language:
            self.language = detect_language(self.full_text())
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Subject":
        fields = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in fields})

    def key(self) -> str:
        return normalize(f"{self.company} {self.title}")
