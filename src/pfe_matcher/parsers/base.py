"""Outils communs aux parsers : lignes de texte avec leurs attributs de mise en page."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from ..schema import Subject


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    x0: float
    y0: float
    x1: float
    y1: float


def page_lines(page: pymupdf.Page) -> list[Line]:
    """Lignes non vides d'une page, triées en ordre de lecture (y puis x)."""
    out: list[Line] = []
    for block in page.get_text("dict")["blocks"]:
        for ln in block.get("lines", []):
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in ln["spans"]).strip()
            size = max(s["size"] for s in spans)
            bold = any(s["flags"] & 16 or "Bold" in s.get("font", "") for s in spans)
            x0, y0, x1, y1 = ln["bbox"]
            out.append(Line(text, round(size, 1), bold, x0, y0, x1, y1))
    out.sort(key=lambda l: (round(l.y0), l.x0))
    return out


def join(lines: list[Line]) -> str:
    """Recompose un paragraphe ; une ligne réduite à une puce est fusionnée avec la suivante."""
    parts: list[str] = []
    pending_bullet = False
    for l in sorted(lines, key=lambda l: (round(l.y0), l.x0)):
        t = l.text.strip()
        if t in {"•", "-", "▪", "●"}:
            pending_bullet = True
            continue
        if pending_bullet:
            t = "• " + t
            pending_bullet = False
        parts.append(t)
    text = "\n".join(parts)
    return text.replace("\n• ", "\n• ").strip()


class BookParser:
    """Un parser par mise en page. `matches` décide s'il s'applique au fichier."""

    name = "base"
    company = ""

    def matches(self, path: Path, doc: pymupdf.Document) -> bool:  # pragma: no cover
        raise NotImplementedError

    def parse(self, path: Path, doc: pymupdf.Document) -> list[Subject]:  # pragma: no cover
        raise NotImplementedError

    def _subject(self, path: Path, page: int, **kw) -> Subject:
        kw.setdefault("company", self.company)
        return Subject(source=f"pfebook:{self.name}", source_file=path.name, page=page, **kw)
