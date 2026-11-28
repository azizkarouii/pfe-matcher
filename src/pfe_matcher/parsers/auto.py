"""Parser automatique pour les books à mise en page inconnue.

Principe (aucune règle propre à un book) :
1. Lignes avec attributs typographiques ; pages en image -> OCR Tesseract, la
   hauteur des lignes servant de « taille de police ».
2. Nettoyage : en-têtes/pieds répétés (dans les marges haute/basse seulement),
   libellés à lettres espacées (« O B J E C T I F S » -> « OBJECTIFS »).
3. Page-sujet : indices d'au moins 2 familles (contexte/objectif ;
   compétences/technologies ; livrables/missions ; durée/profil/lieu).
4. Découpage :
   - marqueurs (« Sujet 01 », « Project 9 », « PFE 04 — ... », « Référence : REF 3 »,
     numéro isolé en gros caractères) : un sujet par marqueur, en colonnes s'ils
     sont alignés horizontalement, sinon en bandes horizontales ;
   - sinon une page = un sujet, titre = bloc de lignes à la plus grande police ;
   - une page sans vrai titre (police proche du corps) qui suit un sujet est
     rattachée à ce sujet (sujet sur deux pages).
5. Pages de présentation exclues par leur titre (« Qui sommes-nous », « How to apply »...).
Sujets marqués extraction_method = "auto" (ou "auto+ocr")."""
from __future__ import annotations

import io
import json
import os
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pymupdf

from ..text_utils import find_duration
from .base import BookParser, Line, join, page_lines

CUES = {
    "contexte": r"contexte|context|description|probl[ée]matique|objectifs?|objectives?|overview|abstract|"
                r"r[ée]sum[ée]|summary|enjeux",
    "competences": r"comp[ée]tences|skills|technolog\w*|profil|profile|environnement technique|stack|outils|"
                   r"tools|pr[ée]requis|requirements|sp[ée]cialit[ée]|dipl[ôo]me",
    "livrables": r"livrables?|deliverables?|t[âa]ches|tasks|travaux|responsabilit\w+|fonctionnalit\w+|"
                 r"features|main topic|expected results|r[ée]sultats attendus",
    "modalites": r"dur[ée]e|duration|\d+\s*(?:à|a|-|to)?\s*\d*\s*(?:mois|months)|stagiaires?|interns?|"
                 r"localisation|location|encadr\w+",
}
# pas de frontière à gauche : libellés recollés du type « REQUIREDSKILLS », « KEYOBJECTIVES »
CUE_RE = {k: re.compile(rf"(?i)({v})\b") for k, v in CUES.items()}
MARKER = re.compile(
    r"(?i)^\s*(?:(?:sujet|projet|project|topic|subject|pfe|stage|offre|th[èe]me|track)\s*(?:n[°o]\.?\s*)?#?\s*\d{1,3}\b"
    r"|r[ée]f[ée]rence\s*:?\s*\S+|r[ée]f\.?\s*:\s*[\w\-]*\d[\w\-]*)")
NUM_MARKER = re.compile(r"^\s*\d{1,2}\s*$")
LABEL_WORDS = re.compile(
    r"(?i)^\W*(sujet|subject|contexte|context|description|abstract|probl[ée]matique.*|objectifs?.*|livrables?.*|deliverables|"
    r"comp[ée]tences.*|technolog.*|profil.*|dur[ée]e.*|missions?.*|t[âa]ches.*|skills.*|required skills|"
    r"requirements.*|environnement technique|impact attendu|kpi|domaine.*|responsabilit.*|sujet prioritaire|"
    r"expected results|main topic items|dipl[ôo]me|sp[ée]cialit[ée]s?|localisation|features|"
    r"expected deliverables|planned training|duration.*|key responsibilities|\d+\.\s.*)\W*$")
NOT_SUBJECT_TITLE = re.compile(
    r"(?i)^\W*(qui sommes|who (are|we)|about|à propos|a propos|pourquoi|why |comment postuler|how to apply|"
    r"apply|candidat|postuler|comment candidater|processus|process|le processus|vision|notre |nos |our |"
    r"valeurs|values|bienvenue|welcome|sommaire|table of contents|contents|catalogue|pfe ?book|contact|"
    r"chiffres|key figures|t[ée]moignages|testimonials|de stagiaires|stagiaires? [àa] coll|merci|thank|join us|rejoignez|ce que nous|"
    r"what we|architecture du nouveau|domaines?|ton pfe|votre pfe|un pfe|présentation de|presentation of|"
    r"\d+ sujets|\d+ projets|\d+ topics|les \d+ |le profil|the profile|faq|questions)")
# codes de sujet du type « IA-04 », « WEB-02 », « CLD-5 » en tête de ligne
CODE_MARKER = re.compile(r"^\s*[A-Z]{2,5}\s?[-–]\s?\d{1,2}\b")


REQ_RE = re.compile(r"(?is)\b(comp[ée]tences[^\n]*|technolog[^\n]*|environnement technique[^\n]*|"
                    r"required skills[^\n]*|useful experience[^\n]*|skills[^\n]*|stack[^\n]*|"
                    r"outils[^\n]*|tools[^\n]*)\n(.{0,700})")


def clean_title(title: str) -> str:
    """« Sujet : X », « PFE – X », « PFE Track 01 - X » -> « X » ;
    « Ingénieur Travaux F/H Numérisation… » -> « Ingénieur Travaux – Numérisation… »."""
    t = re.sub(r"(?i)^\s*(?:sujet|pfe(?:\s*track\s*\d+)?)\s*[:\-–—]\s*", "", title)
    t = re.sub(r"\s*[-–]?\s*\bF\s*/\s*H\b\s*[-–:]?\s*", " – ", t)
    return re.sub(r"\s+", " ", t).strip(" –-:")


def page_set(spec) -> set[int]:
    """[3, "5-7"] ou "3,5-7" -> {3, 5, 6, 7}."""
    items = spec.split(",") if isinstance(spec, str) else spec or []
    out = set()
    for it in items:
        a, _, b = str(it).strip().partition("-")
        if a.strip().isdigit():
            out.update(range(int(a), int(b or a) + 1))
    return out


def layout_hints(path) -> dict:
    """Indications de mise en page facultatives, lues dans le <book>.meta.json :
    exclude_pages (pages de présentation à ignorer) et subject_pages (un sujet par groupe
    de pages, ex. ["5-6", "7-8"] quand chaque fiche tient sur deux pages)."""
    meta = Path(path).with_suffix(".meta.json")
    if not meta.exists():
        return {}
    try:
        return json.loads(meta.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def unspace(text: str) -> str:
    """« P R O B L É M AT I Q U E » -> « PROBLÉMATIQUE » (libellés à lettres espacées)."""
    toks = text.split(" ")
    if len(toks) >= 4 and sum(len(t) <= 2 for t in toks) / len(toks) > 0.7:
        return re.sub(r"\s{2,}", "\x00", text).replace(" ", "").replace("\x00", " ")
    return text


def ocr_lines(page: pymupdf.Page) -> list[Line]:
    """Lignes OCR avec boîte et hauteur (en points PDF) servant de taille de police.
    Résolution adaptée pour que l'image fasse ~2200 px de large (pages « slides »)."""
    import pytesseract
    from PIL import Image

    from .. import config

    dpi = max(72, min(200, int(2200 / (page.rect.width / 72))))
    img = Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png")))
    lang = "eng"
    if (config.TESSDATA / "fra.traineddata").exists():
        os.environ["TESSDATA_PREFIX"] = str(config.TESSDATA)
        lang = "fra+eng"
    pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD
    data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    groups: dict[tuple, list[int]] = {}
    for i, w in enumerate(data["text"]):
        if w.strip() and float(data["conf"][i]) > 30:
            groups.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
    k = 72 / dpi
    out = []
    for idx in groups.values():
        words = " ".join(data["text"][i] for i in idx)
        hs = sorted(data["height"][i] for i in idx)
        x0 = min(data["left"][i] for i in idx) * k
        y0 = min(data["top"][i] for i in idx) * k
        x1 = max(data["left"][i] + data["width"][i] for i in idx) * k
        y1 = max(data["top"][i] + data["height"][i] for i in idx) * k
        out.append(Line(re.sub(r"\bl[oO]T\b", "IoT", words), round(hs[len(hs) // 2] * k, 1), False, x0, y0, x1, y1))
    out.sort(key=lambda l: (round(l.y0), l.x0))
    return out


def cue_families(text: str) -> set[str]:
    return {k for k, r in CUE_RE.items() if r.search(text)}


def body_size(lines: list[Line]) -> float:
    c = Counter()
    for l in lines:
        c[round(l.size)] += len(l.text)
    return c.most_common(1)[0][0] if c else 10.0


class AutoParser(BookParser):
    name = "auto"

    def matches(self, path, doc):
        return True

    # -- lignes nettoyées -------------------------------------------------------------------------
    def _all_lines(self, doc) -> tuple[list[list[Line]], set[int]]:
        pages, ocr_pages = [], set()
        for p in doc:
            lines = page_lines(p)
            if sum(len(l.text) for l in lines) < 80:
                try:
                    lines = ocr_lines(p)
                    ocr_pages.add(p.number + 1)
                except Exception:
                    lines = []
            lines = [replace(l, text=unspace(l.text)) for l in lines if l.size >= 3]  # texte caché
            pages.append((p.rect.height, lines))
        out = []
        if len(pages) >= 4:  # en-têtes / pieds répétés, uniquement dans les marges
            def norm(t):
                return re.sub(r"\d+", "#", t.strip().lower())

            def margin(l, h, body):
                # jamais retirés : marqueurs « SUJET 03 » et numéros de sujet en gros caractères
                if MARKER.match(l.text) or (NUM_MARKER.match(l.text) and l.size >= 1.3 * body):
                    return False
                return l.y0 < 0.09 * h or l.y1 > 0.91 * h
            bodies = [body_size(pg) for _, pg in pages]
            freq = Counter()
            for (h, pg), b in zip(pages, bodies):
                freq.update({norm(l.text) for l in pg if margin(l, h, b)})
            rep = {t for t, n in freq.items() if n >= max(3, 0.3 * len(pages))}
            for (h, pg), b in zip(pages, bodies):
                out.append([l for l in pg if not (margin(l, h, b) and norm(l.text) in rep)])
        else:
            out = [pg for _, pg in pages]
        return out, ocr_pages

    # -- titre : bloc de lignes à la plus grande police ----------------------------------------------
    @staticmethod
    def _title(lines: list[Line]) -> tuple[list[Line], str]:
        cands = [l for l in lines if len(re.sub(r"[^A-Za-zÀ-ÿ]", "", l.text)) >= 5
                 and not LABEL_WORDS.match(l.text.strip()) and not MARKER.match(l.text)]
        if not cands:
            return [], ""
        big = max(l.size for l in cands)
        top = [l for l in cands if l.size >= big * 0.85]
        first = min(top, key=lambda l: (l.y0, l.x0))
        block = [first]
        for l in sorted(top, key=lambda l: l.y0):
            if l is first:
                continue
            prev = block[-1]
            near = -0.3 * big <= l.y0 - prev.y1 < 1.2 * big  # lignes jointives (léger chevauchement)
            aligned = abs(l.x0 - first.x0) < 4 * big or (l.x0 < first.x1 and l.x1 > first.x0)
            if near and aligned:
                block.append(l)
        title = re.sub(r"\s+", " ", " ".join(l.text for l in block)).strip(" -–:·|")
        return block, title

    def _subject_from(self, path, pno, lines, title_lines, title, ocr):
        body = [l for l in lines if l not in title_lines]
        text = join(body)
        dur = find_duration(text)
        m = REQ_RE.search(text)
        return self._subject(path, pno, company="", title=title[:250], description=text,
                             requirements=m.group(2).strip() if m else "", duration=dur,
                             extraction_method="auto+ocr" if ocr else "auto")

    @staticmethod
    def _markers(lines: list[Line]) -> list[Line]:
        body = body_size(lines)
        out = [l for l in lines if MARKER.match(l.text) and len(l.text) < 140]
        if len(out) < 2:  # numéros isolés en gros caractères (« 01 », « 07 »)
            nums = [l for l in lines if NUM_MARKER.match(l.text) and l.size >= 1.3 * body]
            if len(nums) >= 2 or (nums and not out):
                out = out + nums
        return out

    def parse(self, path, doc):
        pages, ocr_pages = self._all_lines(doc)
        hints = layout_hints(path)
        if hints.get("subject_pages"):
            return self._parse_groups(path, pages, ocr_pages, hints["subject_pages"])
        skip = page_set(hints.get("exclude_pages"))
        out = []
        last = None  # dernier sujet (sujets sur deux pages)
        for pno, lines in enumerate(pages, start=1):
            if pno in skip:
                last = None
                continue
            ocr = pno in ocr_pages
            text = "\n".join(l.text for l in lines)
            fams = cue_families(text)
            markers = self._markers(lines)
            explicit = [m for m in markers if MARKER.match(m.text)]
            if len(markers) >= 2 and (fams or len(explicit) >= 2):
                subs = self._split_markers(path, pno, lines, markers, ocr)
                if subs:
                    out += subs
                    last = subs[-1]
                    continue
            if (len(fams) < 2 and not explicit) or len(text) < 200:
                last = None
                continue
            tl, title = self._title([l for l in lines if l not in markers])
            if markers:  # « PFE 04 — MQ Radar : ... » : titre porté par le marqueur
                inline = MARKER.sub("", markers[0].text).strip(" :–-—.|")
                if len(inline) >= 10 and (not title or markers[0].size >= tl[0].size - 0.6):
                    tl, title = [markers[0]], inline
            if last is not None and not markers and self._looks_continuation(lines, tl):
                last.description += "\n" + join(lines)
                continue
            if not title:
                continue
            s = self._subject_from(path, pno, lines, tl, title, ocr)
            out.append(s)
            last = s
        for s in out:
            s.title = clean_title(s.title) or s.title
        return [s for s in out if len(s.title) >= 8 and not NOT_SUBJECT_TITLE.match(s.title)
                and (len(s.description) >= 250
                     or (len(s.description) >= 150 and len(cue_families(s.description)) >= 2)
                     or (getattr(s, "_from_marker", False) and len(s.title) >= 20))]

    def _parse_groups(self, path, pages, ocr_pages, spec):
        """Un sujet par groupe de pages déclaré (titre pris sur la première page)."""
        out = []
        for g in spec:
            nums = [n for n in sorted(page_set([g])) if 1 <= n <= len(pages)]
            if not nums:
                continue
            first = pages[nums[0] - 1]
            markers = self._markers(first)
            tl, title = self._title([l for l in first if l not in markers])
            if not title:
                continue
            s = self._subject_from(path, nums[0], first, tl, clean_title(title) or title,
                                   any(n in ocr_pages for n in nums))
            for n in nums[1:]:  # pages suivantes, dans l'ordre (join trie par position verticale)
                s.description += "\n" + join(pages[n - 1])
            m = REQ_RE.search(s.description)
            s.requirements = m.group(2).strip() if m else s.requirements
            s.duration = s.duration or find_duration(s.description)
            out.append(s)
        return out

    @staticmethod
    def _looks_continuation(lines, title_lines) -> bool:
        """Page suite : le « titre » trouvé est à peine plus grand que le corps du texte."""
        if not title_lines:
            return True
        return title_lines[0].size < body_size(lines) * 1.25

    def _split_markers(self, path, pno, lines, markers, ocr):
        same_row = max(m.y0 for m in markers) - min(m.y0 for m in markers) < 15
        regions = []
        if same_row:  # colonnes, bornées à mi-chemin entre marqueurs (titres centrés)
            xs = sorted(markers, key=lambda m: m.x0)
            cx = [(m.x0 + m.x1) / 2 for m in xs]
            for i, m in enumerate(xs):
                lo = (cx[i - 1] + cx[i]) / 2 if i else -1e9
                hi = (cx[i] + cx[i + 1]) / 2 if i + 1 < len(xs) else 1e9
                regions.append((m, [l for l in lines if lo <= (l.x0 + l.x1) / 2 < hi and l.y0 >= m.y0 - 2]))
        else:  # bandes horizontales ; le titre peut être juste au-dessus d'un marqueur sans titre
            ys = sorted(markers, key=lambda m: m.y0)
            starts = [m.y0 - 2 if len(MARKER.sub("", m.text).strip(" :–-—.|")) >= 10 else m.y0 - 2.2 * m.size
                      for m in ys]
            for i, m in enumerate(ys):
                y_end = starts[i + 1] if i + 1 < len(ys) else 1e9
                regions.append((m, [l for l in lines if starts[i] <= l.y0 < y_end]))
        out = []
        for m, region in regions:
            rest = [l for l in region if l is not m and l not in markers]
            tl, title = self._title(rest)
            inline = MARKER.sub("", m.text).strip(" :–-—.|")
            if len(inline) >= 10:
                cont = [l for l in sorted(rest, key=lambda l: l.y0) if abs(l.size - m.size) < 0.6]
                tl = [m] + cont
                title = re.sub(r"\s+", " ", " ".join([inline] + [l.text for l in cont]))
            if title:
                s = self._subject_from(path, pno, rest, tl, title, ocr)
                s._from_marker = bool(MARKER.match(m.text))  # marqueur explicite (pas un simple numéro)
                out.append(s)
        return out
