"""Structuration du CV : entrées de formation, d'expérience et de projets.

Méthode : classification de chaque ligne (période, établissement, diplôme, en-tête
d'expérience) par motifs lexicaux, puis regroupement en entrées. Un stage / PFE placé
dans la section « Projets » est reconnu comme une expérience."""
from __future__ import annotations

import re

from .skills import get_extractor
from .text_utils import normalize

YEAR = r"(?:19|20)\d{2}"
PERIOD = re.compile(rf"(?i)({YEAR})\s*(?:[-–—/à]|to|au)\s*({YEAR}|pr[ée]sent|aujourd'hui|en cours|now|current)"
                    rf"|(?<!\d)({YEAR})(?!\d)")
DURATION = re.compile(r"(?i)\(?\s*(\d{1,2})\s*(mois|months?|semaines|weeks)\s*\)?")
SCHOOL = re.compile(r"(?i)\b(école|ecole|faculté|faculte|institut|université|universite|university|lycée|lycee|school|"
                    r"polytech\w*|esprit|insat|ensi|enit|enis|eniso|enig|enim|enib|enicar|isi\w*|iset|fst|fss|ihec|"
                    r"sup'?com|tek-?up|iit|ensit|essect|isg|iscae|centrale|msb|medtech)\b")
DEGREE = re.compile(r"(?i)\b(diplôme|diplome|licence|master|mastère|mastere|bachelor|baccalauréat|baccalaureat|bac\b|"
                    r"cycle ing[ée]nieur|ing[ée]nieur|classes? pr[ée]paratoires?|pr[ée]pa\w*|doctorat|phd|bts|dut|"
                    r"engineering degree)")
ROLE = re.compile(r"(?i)\b(stage\w*|stagiaire|intern\w*|projet de fin d'[ée]tudes|pfe|alternan\w+|freelance|"
                  r"consultant\w*|d[ée]veloppeur\w*|developer|ing[ée]nieur\w*|data scientist|analyste|assistant\w*|"
                  r"technicien\w*|chef de projet|summer job|job d'[ée]t[ée])\b")
SEP = re.compile(r"\s+[—–-]\s+|\s*:\s+|\s+chez\s+|\s+at\s+|\s+@\s+")


def _period(text: str) -> dict:
    m = PERIOD.search(text)
    if not m:
        return {}
    if m.group(1):
        end = m.group(2)
        return {"start": m.group(1), "end": end if end[:1].isdigit() else "présent"}
    return {"start": m.group(3), "end": m.group(3)}


def _strip_period(text: str) -> str:
    text = PERIOD.sub("", text)
    text = DURATION.sub("", text)
    return re.sub(r"\s{2,}", " ", text).strip(" :,-–—()")


def parse_education(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    cur: dict = {}

    def push():
        if cur.get("degree") or cur.get("school"):
            entries.append(dict(cur))

    for line in lines:
        per = _period(line)
        rest = _strip_period(line)
        is_school = bool(SCHOOL.search(rest))
        is_degree = bool(DEGREE.search(rest))
        if (is_degree and cur.get("degree")) or (is_school and cur.get("school") and not is_degree):
            push()
            cur = {}
        if is_degree and not cur.get("degree"):
            cur["degree"] = rest
            if is_school and not cur.get("school"):  # « Diplôme d'ingénieur, ESPRIT »
                parts = re.split(r"\s*[,–—-]\s+", rest)
                school = next((p for p in parts if SCHOOL.search(p) and not DEGREE.search(p)), "")
                if school:
                    cur["school"] = school
        elif is_school and not cur.get("school"):
            cur["school"] = rest
        if per and not cur.get("start"):
            cur.update(per)
    push()
    return entries


def _split_header(header: str) -> dict:
    """« Stage d'été 2025 - Startup IA : développement d'un chatbot » ->
    rôle, entreprise, période, durée et description."""
    out: dict = {}
    dur = DURATION.search(header)
    if dur:
        out["duration"] = f"{dur.group(1)} {dur.group(2)}"
    out.update(_period(header))
    clean = _strip_period(header)
    parts = [p.strip() for p in SEP.split(clean, maxsplit=2) if p.strip()]
    if not parts:
        return out
    if ROLE.search(parts[0]) or len(parts) == 1:
        out["role"] = parts[0]
        rest = parts[1:]
    else:  # « Groupe X — Stage PFE »
        out["company"], out["role"] = parts[0], parts[1] if len(parts) > 1 else ""
        rest = parts[2:]
    if rest and "company" not in out:
        out["company"] = rest[0]
        rest = rest[1:]
    if rest:
        out["description"] = " ".join(rest)
    return out


def _is_heading(line: str) -> bool:
    """Sous-titre de rubrique en majuscules (« PROJETS ACADÉMIQUES »)."""
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", line)
    return len(line) < 50 and letters.isupper() and len(letters) >= 5


def _is_role_header(line: str) -> bool:
    return bool(ROLE.search(line[:45])) and not _is_heading(line) and (
        bool(SEP.search(line)) or bool(PERIOD.search(line)) or len(line) < 70)


def parse_experience(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    cur = None
    for line in lines:
        if _is_heading(line):
            continue
        if _is_role_header(line):
            if cur:
                entries.append(cur)
            cur = _split_header(line)
            cur.setdefault("description", "")
            continue
        if cur is None:
            continue
        if not cur.get("start") and PERIOD.search(line) and len(line) < 40:
            cur.update(_period(line))
            dur = DURATION.search(line)
            if dur:
                cur["duration"] = f"{dur.group(1)} {dur.group(2)}"
            continue
        cur["description"] = (cur["description"] + " " + line).strip()
    if cur:
        entries.append(cur)
    return entries


def parse_projects(lines: list[str]) -> tuple[list[dict], list[dict]]:
    """Projets (titre + description) ; les stages / PFE trouvés ici sont renvoyés à part."""
    ext = get_extractor()
    projects: list[dict] = []
    internships: list[dict] = []
    cur = None
    prev_ended = True
    for line in lines:
        if _is_heading(line):
            prev_ended = True
            continue
        if _is_role_header(line):  # stage / PFE décrit dans la rubrique Projets
            cur = _split_header(line)
            cur.setdefault("description", "")
            cur["_exp"] = True
            internships.append(cur)
            prev_ended = False
            continue
        if cur is not None and cur.get("_exp") and not cur.get("start") and PERIOD.search(line) and len(line) < 40:
            cur.update(_period(line))
            dur = DURATION.search(line)
            if dur:
                cur["duration"] = f"{dur.group(1)} {dur.group(2)}"
            continue
        short = len(line) < 75 and not line.rstrip().endswith((".", ",", ";"))
        if short and prev_ended:
            cur = {"title": line.strip(" •-"), "description": ""}
            projects.append(cur)
            prev_ended = False
            continue
        if cur is None or (prev_ended and not short):
            # projet décrit en une phrase : titre = début de la phrase
            head = re.split(r"\s+(?:avec|with|sur|on|en|using)\s+|\s*[(:,]\s*", line, maxsplit=1)[0]
            cur = {"title": head[:70].strip(" .•-"), "description": ""}
            projects.append(cur)
        cur["description"] = (cur["description"] + " " + line).strip()
        prev_ended = line.rstrip().endswith(".")
    for e in internships:
        e.pop("_exp", None)
    out = []
    for p in projects:
        if p["title"] or p["description"]:
            p["skills"] = ext.extract_list(f"{p['title']} {p['description']}", with_implied=False)
            out.append(p)
    return out, internships


def structure_cv(sections: dict[str, str]) -> dict:
    def lines(key):
        return [l.strip() for l in sections.get(key, "").splitlines() if l.strip()]

    education = parse_education(lines("formation"))
    experience = parse_experience(lines("experience"))
    projects, internships = parse_projects(lines("projets"))
    return {"education": education, "experience": experience + internships, "projects": projects}
