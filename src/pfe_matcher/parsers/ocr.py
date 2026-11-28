"""Books scannés / en images (ex. YANE CODE) : OCR Tesseract (fra+eng), puis
segmentation des lignes « Sujet N : ... ». Ces books ne donnent souvent que
des titres et un domaine : la description est alors vide."""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

import pymupdf

from .. import config
from .base import BookParser

SUJET_RE = re.compile(r"^\s*(?:sujet|subject|projet)\s*(\d+)\s*[:\-–]\s*(.*)$", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def ocr_page(page: pymupdf.Page, dpi: int = 300, lang: str = "fra+eng") -> str:
    import pytesseract
    from PIL import Image

    pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD
    dpi = min(dpi, max(72, int(3000 / (page.rect.width / 72))))  # pages « slides » très larges
    img = Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png")))
    if (config.TESSDATA / "fra.traineddata").exists():
        # variable d'env. plutôt que --tessdata-dir : robuste aux chemins avec espaces
        os.environ["TESSDATA_PREFIX"] = str(config.TESSDATA)
    else:  # installation Tesseract par défaut (souvent anglais seul)
        lang = "eng"
    text = pytesseract.image_to_string(img, lang=lang, config="--psm 3")
    return re.sub(r"\bl[oO]T\b", "IoT", text)  # confusion OCR fréquente l/I


def company_from_filename(path: Path) -> str:
    name = re.sub(r"(?i)pfe\s*book", "", path.stem)
    return re.sub(r"[_\-]+", " ", name).strip() or path.stem


class OcrTitlesParser(BookParser):
    name = "ocr"

    def matches(self, path, doc):
        return sum(len(p.get_text().strip()) for p in doc) < 50 * len(doc)

    def parse(self, path, doc):
        from rapidfuzz import fuzz, process

        company = company_from_filename(path)
        subjects = []
        texts = [ocr_page(p) for p in doc]
        # pages « sommaire » : listes à tirets des domaines -> servent à corriger
        # le domaine OCRisé des autres pages (ex. « lol , & Systemes » -> « IoT & Systèmes Embarqués »)
        known_domains = [l.strip()[1:].strip() for t in texts if not SUJET_RE.search(t.replace("\n", "\n "))
                         for l in t.splitlines() if re.match(r"^\s*[-–•]\s*\w", l)]
        for pno, text in enumerate(texts, start=1):
            lines = [l.strip() for l in text.splitlines()]
            emails = EMAIL_RE.findall(text)
            # regroupe les lignes de suite d'un même « Sujet N : »
            items, current, domain_lines, first_sujet_seen = [], None, [], False
            for l in lines:
                m = SUJET_RE.match(l)
                if m:
                    first_sujet_seen = True
                    current = [m.group(2)]
                    items.append(current)
                elif not l:
                    current = None
                elif current is not None and not EMAIL_RE.search(l) and not l.lower().startswith("envoyez"):
                    current.append(l)
                elif not first_sujet_seen:
                    domain_lines.append(l)
            domain = " ".join(domain_lines[-2:]) if domain_lines else ""
            if domain and known_domains:
                best = process.extractOne(domain, known_domains, scorer=fuzz.token_set_ratio)
                if best and best[1] >= 50:
                    domain = best[0]
            for parts in items:
                title = re.sub(r"\s+", " ", " ".join(parts)).strip(" .")
                if len(title) < 8:
                    continue
                subjects.append(self._subject(
                    path, pno, company=company, title=title, domain=domain,
                    description="", extraction_method="ocr",
                    apply_contact=emails[0] if emails else "",
                ))
        return subjects
