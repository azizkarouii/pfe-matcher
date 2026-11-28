"""Book Tradrly : mise en page « plaquette ». Chaque page porte un domaine (27pt)
et un ou deux projets dont le nom est en 18–23pt ; deux projets sur une même
page sont côte à côte (séparés par le milieu de la page)."""
from __future__ import annotations

import re

from .base import BookParser, join, page_lines

NOT_TITLES = {"project overview", "key features", "requirements", "technologies",
              "project integration", "interactive experience", "integration ecosystem"}


class TradrlyParser(BookParser):
    name = "tradrly"
    company = "Tradrly"

    def matches(self, path, doc):
        return "tradrly" in path.name.lower() or "tradrly.net" in doc[0].get_text().lower()

    def parse(self, path, doc):
        subjects = []
        for pno, page in enumerate(doc, start=1):
            lines = page_lines(page)
            header = [l for l in lines if l.size >= 25]
            titles = [l for l in lines if 17 <= l.size < 25 and l.text.lower() not in NOT_TITLES]
            if not titles or not header:
                continue
            # une page de projet décrit toujours l'équipe (Team / Team Size)
            if not any(l.text.startswith("Team") for l in lines):
                continue
            footer_y = page.rect.height * 0.9
            body = [l for l in lines if l not in header and l.y0 < footer_y]
            mid = page.rect.width / 2
            two_cols = len(titles) > 1 and min(t.x0 for t in titles) < mid <= max(t.x0 for t in titles)
            groups = ([(t, [l for l in body if (l.x0 < mid) == (t.x0 < mid)]) for t in titles]
                      if two_cols else [(titles[0], body)])
            for title, content in groups:
                content = [l for l in content if l is not title]
                text = join(content)
                dur = re.search(r"(\d+\s*-\s*\d+\s*months)", text)
                team = re.search(r"Team(?: Size)?:?\s*\n?(.+)", text)
                req = ""
                for key in ("Requirements", "Technologies"):
                    if key in text:
                        req = text.split(key, 1)[1]
                subjects.append(self._subject(
                    path, pno,
                    title=title.text,
                    domain=header[0].text,
                    description=text,
                    requirements=req.strip(),
                    duration=dur.group(1) if dur else "4-6 months",
                    profile=team.group(1).strip() if team else "",
                    apply_contact="tradrly.net/careers",
                ))
        return subjects


class Tradrly2027Parser(BookParser):
    """Book Tradrly 2026-2027 : diapositives en image (aucun texte). Chaque page-sujet
    porte, dans la colonne de gauche, un code (« IA-04 : INTELLIGENCE ARTIFICIELLE »),
    un titre et une description ; le bandeau du bas donne durée, postes, profil et
    technologies. La partie droite (maquettes d'écran) est ignorée : on n'OCRise que
    ces deux zones, ce qui évite le bruit des captures d'interface."""
    name = "tradrly2027"
    company = "Tradrly"
    # « IA-04 », « WB-001 » ; l'OCR lit parfois la lettre O au lieu du chiffre 0 (« IA-O4 »)
    CODE = re.compile(r"\b([A-Z]{2,4})\s*[-–]\s*([\dO]{2,3})\b\s*[:•·«+\-–]*\s*(.*)")

    def matches(self, path, doc):
        return "tradrly" in path.name.lower() and sum(len(p.get_text().strip()) for p in doc) < 50 * len(doc)

    @staticmethod
    def _ocr(page, clip) -> list[str]:
        import io
        import os

        import pymupdf
        import pytesseract
        from PIL import Image

        from .. import config
        os.environ["TESSDATA_PREFIX"] = str(config.TESSDATA)
        pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD
        # 300 dpi en niveaux de gris + segmentation en colonne (psm 4) : titres nettement plus propres
        img = Image.open(io.BytesIO(page.get_pixmap(dpi=300, clip=pymupdf.Rect(*clip)).tobytes("png"))).convert("L")
        txt = pytesseract.image_to_string(img, lang="fra+eng", config="--psm 4")
        return [l.strip() for l in txt.splitlines() if l.strip()]

    @staticmethod
    def _wordy(line: str) -> bool:
        words = re.findall(r"[A-Za-zÀ-ÿ']{3,}", line)
        return len(words) >= 2 or (len(words) == 1 and len(words[0]) >= 6)

    SHORT_OK = {"de", "du", "la", "le", "et", "en", "à", "ia", "ai", "web", "for", "des", "les", "un", "une"}

    @classmethod
    def _clean(cls, title: str) -> str:
        """Retire le bruit OCR : symboles et fragments de 1-2 lettres qui ne sont pas des mots."""
        toks = [t.strip(".,;:—=-–|") for t in title.split()]
        keep = [t for t in toks if re.fullmatch(r"[A-Za-zÀ-ÿ'’\-]{3,}", t) or t.lower() in cls.SHORT_OK]
        return " ".join(keep).strip()

    def parse(self, path, doc):
        out = []
        for pno, page in enumerate(doc, start=1):
            W, H = page.rect.width, page.rect.height
            left = self._ocr(page, (0, 0.08 * H, 0.50 * W, 0.72 * H))
            idx = next((i for i, l in enumerate(left[:6]) if self.CODE.search(l)), None)
            if idx is None:
                continue
            m = self.CODE.search(left[idx])
            code = f"{m.group(1)}-{m.group(2).replace('O', '0')}"
            domain = re.sub(r"[^A-Za-zÀ-ÿ&' ]", "", m.group(3)).strip().title()
            title, desc = [], []
            sentence = re.compile(r"(?i)\b(pour|les|des|qui|avec un|offrant|permet|afin)\b")
            for l in left[idx + 1:]:
                if re.match(r"(?i)missions? cl", l):
                    break
                # fin du titre : ligne longue, ou qui ressemble à une phrase, ou titre déjà de 3 lignes
                starts_desc = title and (len(l) >= 45 or (len(l) >= 25 and sentence.search(l)) or len(title) >= 3)
                if starts_desc or (desc and len(l) >= 20):
                    desc.append(l)
                elif not desc and self._wordy(l) and len(l) < 45:
                    title.append(l)
            bottom = " ".join(self._ocr(page, (0, 0.72 * H, 0.55 * W, 0.95 * H)))
            dur = re.search(r"(\d)\s*(?:à\s*\d\s*)?mois", bottom)
            prof = re.search(r"(?i)(data scientist[^|@©]*|d[ée]veloppeur[^|@©]*|developer[^|@©]*|"
                             r"ing[ée]nieur[^|@©]*|designer[^|@©]*)", bottom)
            tech = bottom.split("Technologies", 1)[1] if "Technologies" in bottom else ""
            tech = re.sub(r"[^\w.+#/ -]", " ", tech)
            out.append(self._subject(
                path, pno, title=self._clean(" ".join(title))[:200], domain=domain,
                description=" ".join(desc), requirements=re.sub(r"\s+", " ", tech).strip(),
                duration=f"{dur.group(1)} mois" if dur else "4-6 mois",
                profile=prof.group(1).strip() if prof else "", department=code,
                extraction_method="ocr", apply_contact="tradrly.net/careers"))
        return [s for s in out if len(s.title) >= 8]
