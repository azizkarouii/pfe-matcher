"""Mode de candidature d'un sujet et génération d'un e-mail de candidature par un LLM.

- `apply_info(subject)` : par règles (sans IA) — site / formulaire / e-mail / page de l'offre.
  Le destinataire est toujours extrait du texte de l'offre, jamais généré par le modèle.
- `generate_mail(subject, cv)` : objet + corps rédigés par un LLM.
  Fournisseur : Gemini (défaut, `GEMINI_API_KEY` dans `.env`) avec repli local Ollama.
  Seuls des éléments utiles du CV sont envoyés (compétences, formation, expériences,
  projets, nom) : ni téléphone, ni adresse, ni e-mail personnels.
"""
from __future__ import annotations

import json
import re

import requests

from . import config
from .cv_parser import CVProfile
from .schema import Subject

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
DOMAIN_RE = re.compile(r"^[\w-]+(\.[\w-]+)+(/\S*)?$")
FORM_RE = re.compile(r"forms\.gle|docs\.google\.com/forms|forms\.office|forms\.microsoft|typeform\.com|"
                     r"jotform|tally\.so|airtable\.com/shr|/forms?(/|$|\?)|formulaire", re.I)


# Lettre de motivation demandée : l'expression doit apparaître dans un contexte de candidature
# (« envoyez votre CV et une lettre de motivation à… »), pour écarter les sujets qui portent sur
# les lettres de motivation (« aider les candidats à améliorer leurs lettres de motivation »).
_LM = r"(?:votre\s+|une\s+|la\s+|d'une\s+|\+\s*)?lettre\s+de\s+motivation|\bLM\b"
COVER_RE = re.compile(
    r"(envoy|joindre|joint|adress|candidat|postul|transmet|dossier|(?<!leur )\bcv\b|curriculum)[^\n]{0,80}?(?:" + _LM + r")"
    r"|(?:" + _LM + r")[^\n]{0,40}?(à\s+envoyer|à\s+adresser|par\s+mail|à\s+l'adresse)"
    r"|(send|submit|include|attach|apply)[^\n]{0,60}?(cover|motivation)\s+letter", re.I)


def needs_cover_letter(s: Subject) -> bool:
    return bool(COVER_RE.search(" ".join([s.description, s.requirements, s.tasks, s.profile, s.apply_contact])))


def apply_mode(s: Subject) -> str:
    """Mode seul (filtre du catalogue) : formulaire | site | email | offre."""
    return apply_info(s)["mode"]


def _url(s: str) -> str:
    s = s.strip().rstrip(".,;)")
    return s if s.lower().startswith("http") else "https://" + s


def _host(u: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", u or "", re.I)
    return m.group(1).lower() if m else ""


def apply_info(s: Subject) -> dict:
    """Comment postuler : {mode, url, email, emails, label}.
    mode : « formulaire » | « site » | « email » | « offre » (pas de contact : page/PDF source)."""
    contact = (s.apply_contact or "").strip()
    emails = list(dict.fromkeys(m.lower() for m in EMAIL_RE.findall(contact)))
    for txt in (s.description, s.requirements, s.tasks, s.profile):
        emails += [m.lower() for m in EMAIL_RE.findall(txt or "") if m.lower() not in emails]
    m = URL_RE.search(contact)
    url = _url(m.group(0)) if m else (_url(contact) if DOMAIN_RE.match(contact) else "")
    # sur un agrégateur (ex. PFEBooks), le « lien » est la page de l'offre elle-même : ce n'est pas
    # un canal de candidature, l'e-mail de l'entreprise cité dans le texte est prioritaire
    on_aggregator = bool(url) and _host(url) == _host(s.source_url)
    is_form = bool(url) and bool(FORM_RE.search(url))
    # lien de candidature explicite (chemin au-delà du domaine) > e-mail > simple domaine
    deep_link = bool(url) and not on_aggregator and bool(re.search(r"https?://[^/]+/.+", url))
    if is_form:
        mode = "formulaire"
    elif deep_link:
        mode = "site"
    elif emails:
        mode = "email"
    elif url:
        mode = "offre" if on_aggregator else "site"
    else:
        mode, url = "offre", s.source_url
    labels = {"formulaire": "Candidature par formulaire en ligne", "site": "Candidature sur le site de l'entreprise",
              "email": "Candidature par e-mail",
              "offre": ("Candidature depuis la page de l'offre" if url else "Aucun contact indiqué dans l'offre")}
    return {"mode": mode, "url": url or s.source_url, "email": emails[0] if emails else "",
            "emails": emails, "label": labels[mode], "source_url": s.source_url,
            "cover_letter": needs_cover_letter(s)}


# --------------------------------------------------------------------------- LLM

def _cv_name(cv: CVProfile) -> str:
    """Nom du candidat : première ligne de l'en-tête si elle ressemble à « Prénom Nom »."""
    for line in (cv.sections.get("entete") or "").splitlines()[:3]:
        line = line.strip()
        if 2 <= len(line.split()) <= 5 and re.fullmatch(r"[A-Za-zÀ-ÿ' .-]+", line):
            return line.title() if line.isupper() else line
    return ""


def _cv_summary(cv: CVProfile) -> dict:
    st = cv.structured or {}
    return {
        "nom": _cv_name(cv) or "[Prénom Nom]",
        "formation": st.get("education", [])[:3],
        "experiences": [{k: e.get(k) for k in ("role", "company", "start", "end", "description")}
                        for e in st.get("experience", [])[:4]],
        "projets": [{k: p.get(k) for k in ("title", "description")} for p in st.get("projects", [])[:5]],
        "competences": cv.skills[:40],
        "competences_demontrees": cv.demonstrated_skills[:25],
    }


def _subject_summary(s: Subject) -> dict:
    return {"entreprise": s.company, "titre": s.title, "lieu": s.location, "duree": s.duration,
            "domaine": s.domain, "description": (s.description or "")[:2500],
            "missions": (s.tasks or "")[:1200], "profil_recherche": (s.requirements or s.profile or "")[:1200],
            "competences": s.skills[:25]}


PROMPT = """Tu rédiges un e-mail de candidature spontanée à un stage de fin d'études (PFE) au nom du candidat.

Règles :
- Langue de l'e-mail : {lang}.
- Objet court et précis : type de stage + intitulé du sujet (+ entreprise si utile).
- Corps de 150 à 230 mots : formule d'appel, intérêt pour le sujet et l'entreprise, 2 ou 3 éléments
  concrets du CV (projets, expériences, compétences) en lien direct avec le sujet, disponibilité,
  mention des pièces jointes ({attachments}), formule de politesse, signature avec le nom du candidat.
- Si l'offre demande des informations précises dans la candidature (spécialité, période de stage,
  référence du sujet…), reprends celles que le CV fournit ; n'invente pas les autres.
- Mise en forme du corps : formule d'appel seule sur sa ligne, 3 ou 4 paragraphes séparés par une
  ligne vide (\\n\\n), formule de politesse puis signature sur des lignes séparées.
- N'invente RIEN : n'utilise que les informations fournies (pas de note, de date, d'école ou de
  chiffre absents du CV). Ton professionnel, naturel, sans superlatifs creux.
- Pas de placeholder sauf « [Prénom Nom] » si le nom est inconnu.

Offre :
{subject}

Candidat :
{cv}

Réponds uniquement en JSON : {{"objet": "...", "corps": "..."}}"""

SCHEMA = {"type": "object", "properties": {"objet": {"type": "string"}, "corps": {"type": "string"}},
          "required": ["objet", "corps"]}


class LLMError(RuntimeError):
    pass


def _gemini(prompt: str) -> dict:
    key = config.GEMINI_API_KEY
    if not key:
        raise LLMError("GEMINI_API_KEY absente (fichier .env)")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.6, "responseMimeType": "application/json",
                                 "responseSchema": SCHEMA}}
    try:
        r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=60)
    except requests.RequestException as e:
        raise LLMError(f"Gemini injoignable : {e}") from e
    if r.status_code != 200:
        msg = r.json().get("error", {}).get("message", r.text[:200]) if r.headers.get(
            "content-type", "").startswith("application/json") else r.text[:200]
        raise LLMError(f"Gemini {r.status_code} : {msg}")
    try:
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise LLMError("Réponse Gemini vide (contenu bloqué ?)") from e
    return json.loads(text)


def _ollama(prompt: str) -> dict:
    try:
        r = requests.post(f"{config.OLLAMA_URL}/api/chat", timeout=180, json={
            "model": config.OLLAMA_MODEL, "stream": False, "format": SCHEMA,
            "options": {"temperature": 0.6},
            "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
    except requests.RequestException as e:
        raise LLMError(f"Ollama ({config.OLLAMA_MODEL}) indisponible : {e}") from e
    return json.loads(r.json()["message"]["content"])


PROVIDERS = {"gemini": (_gemini, lambda: config.GEMINI_MODEL), "ollama": (_ollama, lambda: config.OLLAMA_MODEL)}


def generate_mail(s: Subject, cv: CVProfile, provider: str | None = None) -> dict:
    """{to, cc, subject, body, provider, model, mode, fallback_reason}. Essaie le fournisseur
    demandé (défaut : config.LLM_PROVIDER) puis l'autre en repli."""
    info = apply_info(s)
    lang = "anglais" if s.language == "en" else "français"
    if info["cover_letter"]:
        attachments = "CV and cover letter" if s.language == "en" else "CV et lettre de motivation"
    else:
        attachments = "CV"
    prompt = PROMPT.format(lang=lang, attachments=attachments, subject=json.dumps(_subject_summary(s), ensure_ascii=False, indent=1),
                           cv=json.dumps(_cv_summary(cv), ensure_ascii=False, indent=1))
    first = provider or config.LLM_PROVIDER
    order = [first] + [p for p in PROVIDERS if p != first]
    errors = []
    for name in order:
        fn, model = PROVIDERS[name]
        try:
            out = fn(prompt)
        except (LLMError, ValueError, KeyError) as e:
            errors.append(str(e))
            continue
        return {"to": info["email"], "alternatives": info["emails"][1:],
                "subject": str(out.get("objet", "")).strip(), "body": str(out.get("corps", "")).strip(),
                "provider": name, "model": model(), "mode": info["mode"], "cover_letter": info["cover_letter"],
                "fallback_reason": errors[0] if errors else ""}
    raise LLMError(" | ".join(errors))
