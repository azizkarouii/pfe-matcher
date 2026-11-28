"""Book DRÄXLMAIER : un projet par page, deux colonnes, champs introduits par
des étiquettes en gras (Description:, Tasks:, Profile:, Required Skills:, ...)."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pymupdf

from ..text_utils import find_duration
from .base import BookParser, join, page_lines

LABELS = {
    "description": "description",
    "tasks": "tasks",
    "profile": "profile",
    "required skills": "requirements",
    "number of interns": "nb_interns",
    "duration": "duration",
}


class DraxlmaierParser(BookParser):
    name = "draxlmaier"
    company = "DRÄXLMAIER Group"

    def matches(self, path, doc):
        n = path.name.lower()
        return "draxlmaier" in n or "dräxlmaier" in n or "DRÄXLMAIER" in doc[0].get_text()

    def parse(self, path: Path, doc: pymupdf.Document):
        subjects = []
        for pno, page in enumerate(doc, start=1):
            lines = page_lines(page)
            if not any(l.text.lower().startswith("description:") for l in lines):
                continue
            mid = page.rect.width * 0.55  # séparation des deux colonnes (~230pt)

            title = [l for l in lines if l.size >= 13 and l.y0 > 50]
            dept = next((l.text.split(":", 1)[1].strip() for l in lines
                         if l.text.startswith("Department:")), "")
            loc = next((l.text for l in lines if l.bold and "DRÄXLMAIER" in l.text
                        and "|" not in l.text), "")
            fields: dict[str, list] = {v: [] for v in LABELS.values()}

            for column in (lambda l: l.x0 < mid, lambda l: l.x0 >= mid):
                current = None
                for l in sorted(filter(column, lines), key=lambda l: l.y0):
                    low = l.text.lower()
                    label = next((k for k in LABELS if low.startswith(k + ":")), None)
                    if label:
                        current = LABELS[label]
                        rest = l.text.split(":", 1)[1].strip()
                        if rest:
                            fields[current].append(replace(l, text=rest))
                        continue
                    if (current and l.size < 10 and not l.text.startswith(("Department:", "PFE book"))
                            and not re.fullmatch(r"Project\s+\d+", l.text.strip())):
                        fields[current].append(l)

            def txt(key):
                return join(fields[key])

            nb = re.search(r"\d+", txt("nb_interns"))
            subjects.append(self._subject(
                path, pno,
                title=" ".join(l.text for l in title),
                description=txt("description"),
                tasks=txt("tasks"),
                profile=txt("profile"),
                requirements=txt("requirements"),
                duration=find_duration(txt("duration")) or txt("duration").split("\n")[0],
                nb_interns=int(nb.group()) if nb else None,
                department=dept,
                location=loc.replace("DRÄXLMAIER", "").strip(" -‒"),
            ))
        return subjects
