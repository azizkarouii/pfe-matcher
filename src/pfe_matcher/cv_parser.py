"""Analyse de CV : extraction du texte (PDF, DOCX, TXT ; OCR si PDF image),
découpage en sections (formation, expériences, projets, compétences...) et
extraction des compétences avec la section où elles apparaissent."""
from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .skills import get_extractor
from .text_utils import clean_text, normalize

SECTION_KEYWORDS = {
    "profil": ["profil", "profile", "resume", "summary", "a propos", "about me", "objectif", "objective"],
    "formation": ["formation", "formations", "education", "parcours academique", "etudes", "diplomes",
                  "academic background", "cursus"],
    "experience": ["experience", "experiences", "experiences professionnelles", "experience professionnelle",
                   "professional experience", "work experience", "stages", "internships", "stage"],
    "projets": ["projets", "projects", "projets academiques", "academic projects", "projets personnels",
                "personal projects", "realisations"],
    "competences": ["competences", "competences techniques", "skills", "technical skills", "hard skills",
                    "technologies", "outils", "tools", "savoir-faire", "connaissances techniques"],
    "certifications": ["certifications", "certificats", "certificates", "formations certifiantes"],
    "langues": ["langues", "languages"],
    "activites": ["vie associative", "activites", "activities", "extra-curricular", "centres d'interet",
                  "interests", "loisirs", "hobbies", "associations", "benevolat", "volunteering"],
}
# Sections où une compétence est « démontrée » (utilisée), pas seulement listée
DEMONSTRATED = {"experience", "projets"}


@dataclass
class CVProfile:
    name: str
    text: str
    sections: dict[str, str] = field(default_factory=dict)
    skills: list[str] = field(default_factory=list)
    skill_sections: dict[str, list[str]] = field(default_factory=dict)  # compétence -> sections
    structured: dict = field(default_factory=dict)  # formation / expériences / projets (cv_structure)
    extra_skills: list[str] = field(default_factory=list)  # hors taxonomie (skill_nlp)

    @property
    def demonstrated_skills(self) -> list[str]:
        return sorted(s for s, secs in self.skill_sections.items() if DEMONSTRATED & set(secs))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["demonstrated_skills"] = self.demonstrated_skills
        return d


def read_document(path: Path | None = None, data: bytes | None = None, filename: str = "") -> str:
    """Texte brut d'un CV (chemin ou octets)."""
    name = (filename or (path.name if path else "")).lower()
    if data is None and path is not None:
        data = Path(path).read_bytes()
    if name.endswith(".pdf"):
        import pymupdf
        doc = pymupdf.open(stream=data, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        if len(text.strip()) < 100:  # CV scanné / exporté en image
            from .parsers.ocr import ocr_page
            text = "\n".join(ocr_page(p) for p in doc)
        return text
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    return data.decode("utf-8", errors="ignore")


def _heading(line: str) -> str | None:
    n = normalize(line).strip(" :-•|_*#")
    if not n or len(n) > 45:
        return None
    for sec, kws in SECTION_KEYWORDS.items():
        if n in kws or any(n.startswith(k + " ") or n.startswith(k + ":") for k in kws if len(k) > 5):
            return sec
    return None


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"entete": []}
    current = "entete"
    for line in text.splitlines():
        sec = _heading(line)
        if sec:
            current = sec
            sections.setdefault(current, [])
            continue
        if line.strip():
            sections.setdefault(current, []).append(line.strip())
    return {k: "\n".join(v) for k, v in sections.items() if v}


def parse_cv(path: Path | None = None, data: bytes | None = None, filename: str = "") -> CVProfile:
    text = clean_text(read_document(path, data, filename))
    sections = split_sections(text)
    ext = get_extractor()
    skill_sections: dict[str, list[str]] = {}
    for sec, content in sections.items():
        for sk in ext.extract_list(content):
            skill_sections.setdefault(sk, []).append(sec)
    name = Path(filename or (path.name if path else "cv")).stem
    from .cv_structure import structure_cv
    extra = []
    from .skill_nlp import current_method
    if current_method() != "dict":  # compétences hors taxonomie du CV (même méthode que les sujets)
        from .skill_nlp import extract_skills_nlp
        # section Compétences seulement : les projets/expériences apportent des noms propres
        # (« PneumoCheck », « Groupe Sindibad ») qui ne sont pas des compétences
        extra = extract_skills_nlp(sections.get("competences", ""), sections.get("competences", ""),
                                   method=current_method())["extra"]
    return CVProfile(name=name, text=text, sections=sections,
                     skills=sorted(skill_sections), skill_sections=skill_sections,
                     structured=structure_cv(sections), extra_skills=extra)


def cv_chunks(cv: CVProfile, max_words: int = 60) -> list[str]:
    """Découpe le CV en passages courts (pour les embeddings, limités à ~128 tokens)."""
    chunks = []
    for sec, content in cv.sections.items():
        if sec in ("entete", "langues", "activites"):
            continue
        buf: list[str] = []
        for line in re.split(r"\n|(?<=[.;])\s", content):
            words = line.split()
            if not words:
                continue
            if sum(len(b.split()) for b in buf) + len(words) > max_words and buf:
                chunks.append(" ".join(buf))
                buf = []
            buf.append(line.strip())
        if buf:
            chunks.append(" ".join(buf))
    return [c for c in chunks if len(c.split()) >= 3] or [cv.text[:1000]]
