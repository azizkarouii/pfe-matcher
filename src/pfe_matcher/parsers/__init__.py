"""Registre des parsers de PFE books. Pour ajouter une source : créer une classe
BookParser avec `matches` / `parse` et l'insérer dans PARSERS (avant les replis)."""
from __future__ import annotations

from pathlib import Path

import pymupdf

from ..schema import Subject
from .auto import AutoParser
from .capgemini import CapgeminiParser
from .draxlmaier import DraxlmaierParser
from .etafakna import ETafaknaParser
from .ocr import OcrTitlesParser
from .tradrly import Tradrly2027Parser, TradrlyParser

PARSERS = [CapgeminiParser(), DraxlmaierParser(), ETafaknaParser(), TradrlyParser(), Tradrly2027Parser(),
           OcrTitlesParser(), AutoParser()]


def parse_book(path: Path) -> tuple[str, list[Subject]]:
    doc = pymupdf.open(path)
    for parser in PARSERS:
        if parser.matches(path, doc):
            subjects = parser.parse(path, doc)
            if subjects or parser is PARSERS[-1]:
                return parser.name, subjects
    return "none", []
