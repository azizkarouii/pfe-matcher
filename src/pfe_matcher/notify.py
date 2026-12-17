"""Notifications : après une collecte, envoie à chaque profil (CV de data/raw/cvs/) les N
meilleurs sujets (20 par défaut) parmi les seuls nouveaux de la campagne en cours. Les offres
déjà connues et simplement republiées ne comptent pas comme nouvelles. Sortie : fichier JSON dans data/notifications/ (affiché par le front) et,
si configuré, un e-mail.

Configuration e-mail (au choix) :
- variables d'environnement ou fichier .env : PFE_SMTP_HOST, PFE_SMTP_PORT (587), PFE_SMTP_USER,
  PFE_SMTP_PASSWORD, PFE_NOTIFY_TO ;
- ou fichier data/notify_config.json : {"smtp_host": "...", "smtp_port": 587,
  "smtp_user": "...", "smtp_password": "...", "to": "..."} (non versionné)."""
from __future__ import annotations

import json
import logging
import os
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path

from . import config
from .cv_parser import parse_cv
from .matching import recommend
from .store import Store, now
from .text_utils import normalize

CV_EXT = {".pdf", ".docx", ".txt"}
CONFIG_FILE = config.DATA / "notify_config.json"


LANG_TAG = re.compile(r"(?:^|[ _.-])(fr|french|francais|français|en|eng|english|anglais)(?=$|[ _.-])", re.I)


def cv_language(path: Path) -> str:
    """Langue d'un CV d'après son nom (« cv_eng Nom.pdf » -> en) ; français par défaut."""
    m = LANG_TAG.search(path.stem)
    return "en" if m and m.group(1).lower().startswith(("en", "an")) else "fr"


def profile_variants() -> list[dict[str, Path]]:
    """Une entrée par personne : {langue: CV}. « cv_fr Nom » et « cv_eng Nom » sont les deux
    versions du même CV. Fichiers directement dans data/raw/cvs/ (pas les exemples)."""
    people: dict[str, dict[str, Path]] = {}
    for p in sorted(config.RAW_CVS.glob("*")):
        if p.suffix.lower() in CV_EXT:
            people.setdefault(normalize(LANG_TAG.sub(" ", p.stem)), {}).setdefault(cv_language(p), p)
    return list(people.values())


def profile_cvs() -> list[Path]:
    """CVs suivis : un seul par personne (la version française si elle existe)."""
    return sorted(v.get("fr") or next(iter(v.values())) for v in profile_variants())


def email_settings() -> dict:
    cfg = {}
    if CONFIG_FILE.exists():
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    env = {"smtp_host": "PFE_SMTP_HOST", "smtp_port": "PFE_SMTP_PORT", "smtp_user": "PFE_SMTP_USER",
           "smtp_password": "PFE_SMTP_PASSWORD", "to": "PFE_NOTIFY_TO"}
    for key, var in env.items():
        if os.environ.get(var):
            cfg[key] = os.environ[var]
    return cfg


def current_campaign(subjects) -> str:
    camps = sorted({s.campaign for s in subjects if s.campaign}, reverse=True)
    return camps[0] if camps else ""


def compute_notifications(store: Store, new_ids: set[str], top_n: int = 20, method: str = "hybrid") -> list[dict]:
    """Top `top_n` de chaque profil parmi les sujets `new_ids` ; le rang est celui parmi les nouveaux."""
    subjects = store.subjects()
    camp = current_campaign(subjects)
    if camp:
        subjects = [s for s in subjects if s.campaign == camp]
    new_ids = store.truly_new(new_ids) & {s.id for s in subjects}
    if not new_ids:
        return []
    first_seen = store.first_seen_map()
    out = []
    for cv_path in profile_cvs():
        cv = parse_cv(cv_path)
        done = store.already_notified(cv.name)
        fresh = recommend(cv, subjects, method=method, top_k=top_n, only=new_ids - done)
        if fresh:
            out.append({"profile": cv.name, "campaign": camp, "items": [{
                "subject_id": r["subject"]["id"], "rank": r["rank"], "score": r["score"],
                "title": r["subject"]["title"], "company": r["subject"]["company"],
                "location": r["subject"]["location"], "contact": r["subject"]["apply_contact"],
                "source_url": r["subject"]["source_url"], "first_seen": first_seen.get(r["subject"]["id"], ""),
                "matched_skills": r["explanation"]["matched_skills"][:6],
                "missing_skills": r["explanation"]["missing_skills"][:4],
                "why": r["explanation"]["summary"]} for r in fresh]})
            store.mark_notified(cv.name, [r["subject"]["id"] for r in fresh])
    return out


def send(notifs: list[dict]) -> Path | None:
    if not notifs:
        return None
    path = config.NOTIFICATIONS / f"notif_{now().replace(':', '-')}.json"
    path.write_text(json.dumps(notifs, ensure_ascii=False, indent=2), encoding="utf-8")
    cfg = email_settings()
    if cfg.get("smtp_host") and cfg.get("to"):
        msg = EmailMessage()
        msg["Subject"] = f"[PFE] {sum(len(n['items']) for n in notifs)} sujet(s) pertinent(s) pour vous"
        msg["From"] = cfg.get("smtp_user") or cfg["to"]
        msg["To"] = cfg["to"]
        body = []
        for n in notifs:
            body.append(f"Profil : {n['profile']} — campagne {n.get('campaign', '')}")
            body += [f"  #{i['rank']} {i['title']} — {i['company']}\n     {i['why']}\n     {i['source_url'] or i['contact']}"
                     for i in n["items"]]
        msg.set_content("\n".join(body))
        try:
            with smtplib.SMTP(cfg["smtp_host"], int(cfg.get("smtp_port", 587)), timeout=30) as s:
                s.starttls()
                if cfg.get("smtp_user"):
                    s.login(cfg["smtp_user"], cfg.get("smtp_password", ""))
                s.send_message(msg)
        except (OSError, smtplib.SMTPException) as e:  # la notification reste visible dans l'interface
            logging.getLogger(__name__).error("e-mail de notification non envoyé : %s", e)
    return path


def list_notifications(limit: int = 20) -> list[dict]:
    out = []
    for f in sorted(config.NOTIFICATIONS.glob("notif_*.json"), reverse=True)[:limit]:
        ts = f.stem.removeprefix("notif_")
        ts = ts[:13] + ":" + ts[14:16] + ":" + ts[17:]  # 2026-11-12T13-55-03+00-00 -> ISO
        out.append({"id": f.stem, "ts": ts.replace("+00-00", "+00:00"),
                    "batches": json.loads(f.read_text(encoding="utf-8"))})
    return out
