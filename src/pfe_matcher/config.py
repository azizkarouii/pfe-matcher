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
RESULTS = ROOT / "results"
NOTIFICATIONS = DATA / "notifications"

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
