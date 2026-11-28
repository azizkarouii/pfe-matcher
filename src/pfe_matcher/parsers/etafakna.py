"""Book E-Tafakna : un poste par page. Titre en très gros caractères, durée,
puis blocs « Role: » et « Skills: »."""
from __future__ import annotations

import re

from .base import BookParser, join, page_lines


class ETafaknaParser(BookParser):
    name = "etafakna"
    company = "E-Tafakna"

    def matches(self, path, doc):
        return "tafakna" in path.name.lower() or "E-Tafakna" in doc[0].get_text()

    def parse(self, path, doc):
        subjects = []
        for pno, page in enumerate(doc, start=1):
            lines = page_lines(page)
            role = next((l for l in lines if l.text.lower().startswith("role:")), None)
            skills = next((l for l in lines if l.text.lower().startswith("skills:")), None)
            if not role or not skills:
                continue
            dur = next((l for l in lines if re.search(r"\bmonths?\b", l.text, re.I)), None)
            big = max(l.size for l in lines)
            title = [l for l in lines if l.size >= big * 0.8]
            role_lines = [l for l in lines if role.y0 < l.y0 < skills.y0 and l.x0 >= role.x0 - 5]
            skill_lines = [l for l in lines if l.y0 > skills.y0 and l.x0 >= skills.x0 - 5]
            subjects.append(self._subject(
                path, pno,
                title=" ".join(l.text for l in title),
                description=join(role_lines),
                tasks=join(role_lines),
                requirements=join(skill_lines),
                duration=dur.text if dur else "",
                apply_contact="cv@e-tafakna.com",
            ))
        return subjects
