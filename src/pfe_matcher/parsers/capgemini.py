"""Book Capgemini : un sujet par page.
Titre en 28pt gras ; description ; bloc « Profil » suivi de : nb stagiaires,
spécialités, durée, technologies."""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from .base import BookParser, join, page_lines


class CapgeminiParser(BookParser):
    name = "capgemini"
    company = "Capgemini"

    def matches(self, path: Path, doc: pymupdf.Document) -> bool:
        return "capgemini" in path.name.lower() or "Capgemini" in doc[min(2, len(doc) - 1)].get_text()

    def parse(self, path, doc):
        subjects = []
        for pno, page in enumerate(doc, start=1):
            lines = page_lines(page)
            profil = next((l for l in lines if l.text.lower().startswith("profil")), None)
            titles = [l for l in lines if l.size >= 24 and l.x0 < 700 and l.bold]
            if not profil or not titles:
                continue
            title_bottom = max(l.y1 for l in titles)
            body = [l for l in lines if 10 <= l.size < 24 and l not in titles]
            if profil.x0 > 0.3 * page.rect.width:
                # book 2027 : description à gauche, bloc « Profil » en colonne de droite
                col = profil.x0 - 15
                desc = [l for l in body if l.x0 < col and l.y0 >= title_bottom
                        and l.text.strip().lower() != "description"]
                after = sorted((l for l in body if l.x0 >= col and l.y0 > profil.y0 + 1), key=lambda l: l.y0)
            else:
                desc = [l for l in body if title_bottom <= l.y0 < profil.y0
                        and l.text.strip().lower() != "description"]
                after = sorted((l for l in body if l.y0 > profil.y0 + 1), key=lambda l: l.y0)

            nb, specialties, duration, tech = None, [], "", []
            seen_duration = False
            for l in after:
                t = l.text.strip()
                if t.lower() == "description":
                    continue
                m = re.match(r"(\d+)\s*stagiaires?", t, re.I)
                if m:
                    nb = int(m.group(1))
                elif not seen_duration and re.search(r"\bmois\b", t, re.I):
                    duration, seen_duration = t, True
                elif seen_duration:
                    tech.append(t)
                else:
                    specialties.append(re.sub(r"^\(\d+\)\s*", "", t))

            subjects.append(self._subject(
                path, pno,
                title=" ".join(l.text for l in sorted(titles, key=lambda l: l.y0)),
                description=join(desc),
                requirements=" ".join(tech),
                profile=profil.text.split(":", 1)[-1].strip(),
                specialties=specialties,
                duration=duration,
                nb_interns=nb,
                apply_contact="stagetunisie.tn@capgemini.com",
            ))
        return subjects
