"""Suivi des candidatures : statut d'un sujet, date d'envoi et date de relance.

Règles (dates au format AAAA-MM-JJ, jour local) :
- « envoye » : date d'envoi = celle donnée, sinon l'ancienne, sinon aujourd'hui ;
  relance prévue FOLLOW_UP_DAYS jours après l'envoi (sauf date donnée).
- « relance » : on vient de relancer ; prochaine relance FOLLOW_UP_DAYS jours après aujourd'hui.
- « reponse » / « refus » : plus de relance.
- « a_postuler » : ni envoi ni relance.
Une date de relance déjà fixée est gardée quand on ne fait que réenregistrer (note, date d'envoi),
sauf `reset=True` (une nouvelle relance vient d'être faite).
Une relance est due quand le statut est « envoye » ou « relance » et que sa date est passée.
Les données restent dans la base locale (data/processed, non versionnée)."""
from __future__ import annotations

from datetime import date, timedelta

STATUSES = ("a_postuler", "envoye", "relance", "reponse", "refus")
LABELS = {"a_postuler": "À postuler", "envoye": "Envoyée", "relance": "Relancée",
          "reponse": "Réponse reçue", "refus": "Refus"}
FOLLOW_UP_DAYS = 10
WAITING = ("envoye", "relance")


def _day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError as e:
        raise ValueError(f"Date invalide : {value!r} (attendu AAAA-MM-JJ)") from e


def next_state(status: str, previous: dict | None = None, today: date | None = None,
               applied_at: str | None = None, follow_up: str | None = None, reset: bool = False) -> dict:
    """Nouvel état {status, applied_at, follow_up} après un changement de statut ou de dates."""
    if status not in STATUSES:
        raise ValueError(f"Statut inconnu : {status!r}")
    today = today or date.today()
    prev = previous or {}
    if reset:
        prev = {k: v for k, v in prev.items() if k != "follow_up"}
    applied = _day(applied_at) or _day(prev.get("applied_at"))
    follow = _day(follow_up)
    if status == "a_postuler":
        applied, follow = None, None
    elif status == "envoye":
        applied = applied or today
        if follow is None:
            same = prev.get("status") == "envoye" and _day(prev.get("applied_at")) == applied
            follow = _day(prev.get("follow_up")) if same else None
            follow = follow or applied + timedelta(days=FOLLOW_UP_DAYS)
    elif status == "relance":
        applied = applied or today
        if follow is None:
            kept = _day(prev.get("follow_up")) if prev.get("status") == "relance" else None
            follow = kept or today + timedelta(days=FOLLOW_UP_DAYS)
    else:  # reponse, refus
        follow = None
    return {"status": status,
            "applied_at": applied.isoformat() if applied else None,
            "follow_up": follow.isoformat() if follow else None}


def is_due(app: dict, today: date | None = None) -> bool:
    """Vrai si une relance est à faire (date de relance atteinte, toujours sans réponse)."""
    follow = _day(app.get("follow_up"))
    return app.get("status") in WAITING and follow is not None and follow <= (today or date.today())
