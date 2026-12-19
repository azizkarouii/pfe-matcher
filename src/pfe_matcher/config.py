"""Chemins et paramètres globaux du projet."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW_BOOKS = DATA / "raw" / "pfebooks"
RAW_CVS = DATA / "raw" / "cvs"
RAW_WEB = DATA / "raw" / "web"
PROCESSED = DATA / "processed"
ANNOTATIONS = DATA / "annotations"
TAXONOMY = DATA / "taxonomy" / "skills.json"
SOURCES = DATA / "sources" / "sources.json"
TESSDATA = DATA / "tessdata"
DB_PATH = PROCESSED / "pfe.sqlite"
APPLICATIONS_BACKUP = DATA / "suivi" / "candidatures.json"
RESULTS = ROOT / "results"
NOTIFICATIONS = DATA / "notifications"


def _load_env(path: Path) -> None:
    """Charge un fichier .env simple (CLE=valeur) sans écraser les variables déjà définies."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env(ROOT / ".env")

# Génération des e-mails de candidature (apply.py) : "gemini" (défaut) ou "ollama" (local),
# l'autre fournisseur sert de repli en cas d'échec.
LLM_PROVIDER = os.environ.get("PFE_LLM_PROVIDER", "gemini")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma3:4b")

TESSERACT_CMD = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

# Extraction des compétences : "auto" | "dict" | "dict+emb" | "dict+gliner" | "dict+gliner+emb"
# "auto" = dict+gliner si le modèle GLiNER est présent (data/models/), sinon dict+emb
SKILL_METHOD = os.environ.get("PFE_SKILL_METHOD", "auto")

# Modèle multilingue (FR/EN) : les sujets mélangent français et anglais.
EMBEDDING_MODEL = os.environ.get(
    "PFE_EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

for _d in (PROCESSED, ANNOTATIONS, RESULTS, NOTIFICATIONS, RAW_WEB):
    _d.mkdir(parents=True, exist_ok=True)
