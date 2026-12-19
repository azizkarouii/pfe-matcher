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
import time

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
    return s.alt_cover_letter or bool(COVER_RE.search(" ".join([s.description, s.requirements, s.tasks, s.profile, s.apply_contact])))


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
    emails = emails or list(s.alt_emails)  # à défaut : contact donné par un doublon (ex. PFEBooks)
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
- Langue de l'e-mail : {lang}, pour l'objet comme pour le corps, même si le CV, l'offre ou cette
  consigne sont dans une autre langue.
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
- N'attribue au candidat que des compétences présentes dans la partie « Candidat ». L'offre demande
  aussi celles-ci, que le CV ne mentionne PAS : {missing}. Ne dis jamais qu'il les maîtrise ou les a
  pratiquées ; n'en parle pas.
- Pas de placeholder sauf « [Prénom Nom] » si le nom est inconnu.

Offre :
{subject}

Candidat :
{cv}

Réponds uniquement en JSON : {{"objet": "...", "corps": "..."}}"""

FOLLOW_UP_PROMPT = """Tu rédiges un e-mail de RELANCE au nom d'un candidat qui a déjà postulé à un stage de fin
d'études (PFE) et n'a pas reçu de réponse.

Règles :
- Langue de l'e-mail : {lang}, pour l'objet comme pour le corps.
- Objet : « Relance » (ou « Follow-up » en anglais) + intitulé du sujet.
- Corps de 60 à 110 mots : formule d'appel, rappel de la candidature envoyée {sent}, intérêt
  toujours vif pour le sujet avec UN seul élément concret du CV, question polie sur l'état du
  recrutement, disponibilité pour un échange, CV de nouveau joint, formule de politesse, signature.
- Ton courtois et bref, jamais insistant ni culpabilisant. Formule d'appel, paragraphes et signature
  séparés par des lignes vides (\\n\\n).
- N'invente RIEN : aucun échange, entretien ou interlocuteur supposé. N'attribue au candidat que des
  compétences de la partie « Candidat » ; l'offre demande aussi celles-ci, absentes du CV, à ne pas
  évoquer : {missing}.

Offre :
{subject}

Candidat :
{cv}

Réponds uniquement en JSON : {{"objet": "...", "corps": "..."}}"""


def _sent_on(applied_at: str | None, language: str) -> str:
    """« le 03/12/2026 » / « on 3 December 2026 », à recopier dans la relance."""
    if not applied_at:
        return "récemment (date inconnue : ne pas en citer)"
    y, m, d = applied_at[:10].split("-")
    if language == "en":
        months = ("January February March April May June July August September October November December").split()
        return f"on {int(d)} {months[int(m) - 1]} {y}"
    return f"le {d}/{m}/{y}"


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
        for wait in (3, 6, 0):  # 503 = modèle momentanément saturé : deux nouvelles tentatives
            r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=60)
            if r.status_code != 503 or not wait:
                break
            time.sleep(wait)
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


def mail_language(s: Subject) -> str:
    """Langue du mail et du CV joint : celle de l'offre."""
    return "en" if s.language == "en" else "fr"


# Le candidat parle de lui (« mes compétences en… », « j'ai développé… », « I am proficient in… »)
CLAIM_RE = re.compile(
    r"\bj['’](?:ai|avais)\b|\bm['’](?:a|ont)\b|\bje (?:maîtrise|possède|dispose|connais|suis (?:à l['’]aise|familier|familière|compétente?))"
    r"|\b(?:mes|ma|mon) (?:\w+ )?(?:compétences?|expériences?|expertise|maîtrise|connaissances?|projets?|parcours|formation|stages?)\b"
    r"|\bI(?:['’]ve| (?:\w+ )?(?:have|possess|developed|built|worked|used|gained|master))\b|\b(?:proficient|skilled|experienced|familiar)\b"
    r"|\bmy (?:\w+ )?(?:skills?|experiences?|expertise|knowledge|background|projects?|internships?|proficiency)\b", re.I)
# « Ce projet juridique m'intéresse, car il correspond à mes compétences » : deux propositions
CLAUSE_RE = re.compile(r"(?<=[.!?;])\s+|\n+|,?\s+(?=(?:car|puisque|parce que|because|since)\b)", re.I)


def unsupported_skills(body: str, s: Subject, missing: list[str]) -> list[dict]:
    """Compétences absentes du CV que le mail semble attribuer au candidat : [{skill, sentence}].
    Contrôle par le dictionnaire, sans IA. Ne sont regardées que les propositions où le candidat
    parle de lui ; l'intitulé du sujet et le nom de l'entreprise (« Nexor Robotics ») sont ignorés."""
    from .skills import get_extractor
    ext, out = get_extractor(), {}
    names = [re.escape(n) for n in (s.title, s.company) if n.strip()]
    for clause in CLAUSE_RE.split(body):
        if not CLAIM_RE.search(clause):
            continue
        text = re.sub("|".join(names), " ", clause, flags=re.I) if names else clause
        for k in ext.extract_list(text):
            if k in missing:
                out.setdefault(k, clause.strip())
    return [{"skill": k, "sentence": c} for k, c in out.items()]


def generate_mail(s: Subject, cv: CVProfile, provider: str | None = None, language: str = "",
                  follow_up: bool = False, applied_at: str | None = None) -> dict:
    """{to, cc, subject, body, language, provider, model, mode, fallback_reason}. Langue : celle de
    l'offre sauf choix explicite (« fr » / « en »). Essaie le fournisseur demandé (défaut :
    config.LLM_PROVIDER) puis l'autre en repli. `follow_up` : relance d'une candidature envoyée le
    `applied_at`, au lieu d'une première candidature."""
    info = apply_info(s)
    language = language or mail_language(s)
    lang = "anglais" if language == "en" else "français"
    if info["cover_letter"]:
        attachments = "CV and cover letter" if language == "en" else "CV et lettre de motivation"
    else:
        attachments = "CV"
    missing = [k for k in s.skills if k not in cv.skills]
    fields = {"lang": lang, "missing": ", ".join(missing) or "aucune",
              "subject": json.dumps(_subject_summary(s), ensure_ascii=False, indent=1),
              "cv": json.dumps(_cv_summary(cv), ensure_ascii=False, indent=1)}
    if follow_up:
        prompt = FOLLOW_UP_PROMPT.format(sent=_sent_on(applied_at, language), **fields)
    else:
        prompt = PROMPT.format(attachments=attachments, **fields)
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
                "language": language, "provider": name, "model": model(), "mode": info["mode"],
                "cover_letter": info["cover_letter"] and not follow_up, "follow_up": follow_up,
                "unsupported": unsupported_skills(str(out.get("corps", "")), s, missing),
                "fallback_reason": errors[0] if errors else ""}
    raise LLMError(" | ".join(errors))
