"""Stockage SQLite des sujets, des fichiers traités et des exécutions de collecte.
(SQLite suffit pour le prototype ; le schéma se porte tel quel sur PostgreSQL.)"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .schema import Subject
from .text_utils import normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    company TEXT, title TEXT, source TEXT, source_file TEXT,
    content_hash TEXT, data TEXT NOT NULL,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, sha1 TEXT, parser TEXT, n_subjects INTEGER, parsed_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, n_total INTEGER, n_new INTEGER,
    n_updated INTEGER, new_ids TEXT, kind TEXT
);
CREATE TABLE IF NOT EXISTS notified (
    profile TEXT, subject_id TEXT, ts TEXT, PRIMARY KEY (profile, subject_id)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS applications (
    subject_id TEXT PRIMARY KEY, status TEXT NOT NULL, applied_at TEXT, follow_up TEXT,
    note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path = config.DB_PATH):
        self.path = path
        self._local = threading.local()
        self.conn.executescript(SCHEMA)
        self._add_run_kind()
        # sauvegarde du suivi hors de la base : seule donnée que la collecte ne sait pas refaire
        self.backup = config.APPLICATIONS_BACKUP if Path(path) == config.DB_PATH else None
        self.restore_applications()

    @property
    def conn(self) -> sqlite3.Connection:
        """Une connexion par thread : l'API sert les requêtes en parallèle, et une connexion partagée
        mélange leurs résultats (sujet existant « introuvable », erreur « API misuse »)."""
        if not hasattr(self._local, "conn"):
            self._local.conn = sqlite3.connect(self.path)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    # --- sujets -------------------------------------------------------------
    def upsert(self, subjects: list[Subject]) -> tuple[list[str], list[str]]:
        """Insère / met à jour. Retourne (ids nouveaux, ids modifiés)."""
        ts = now()
        new, updated = [], []
        cur = self.conn.cursor()
        for s in subjects:
            row = cur.execute("SELECT content_hash FROM subjects WHERE id=?", (s.id,)).fetchone()
            data = json.dumps(s.to_dict(), ensure_ascii=False)
            if row is None:
                cur.execute("INSERT INTO subjects VALUES (?,?,?,?,?,?,?,?,?,1)",
                            (s.id, s.company, s.title, s.source, s.source_file, s.content_hash, data, ts, ts))
                new.append(s.id)
            else:
                if row["content_hash"] != s.content_hash:
                    updated.append(s.id)
                cur.execute("UPDATE subjects SET data=?, content_hash=?, last_seen=?, active=1 WHERE id=?",
                            (data, s.content_hash, ts, s.id))
        self.conn.commit()
        return new, updated

    def deactivate_missing(self, seen_ids: set[str]) -> int:
        """Marque inactifs les sujets qui ne figurent plus dans aucune source."""
        rows = self.conn.execute("SELECT id FROM subjects WHERE active=1").fetchall()
        gone = [r["id"] for r in rows if r["id"] not in seen_ids]
        self.conn.executemany("UPDATE subjects SET active=0 WHERE id=?", [(i,) for i in gone])
        self.conn.commit()
        return len(gone)

    def subjects(self, active_only: bool = True) -> list[Subject]:
        q = "SELECT data, first_seen FROM subjects" + (" WHERE active=1" if active_only else "")
        out = []
        for r in self.conn.execute(q + " ORDER BY company, title"):
            s = Subject.from_dict(json.loads(r["data"]))
            s.first_seen = r["first_seen"]  # attribut dynamique pour l'affichage
            out.append(s)
        return out

    def get(self, sid: str) -> Subject | None:
        r = self.conn.execute("SELECT data FROM subjects WHERE id=?", (sid,)).fetchone()
        return Subject.from_dict(json.loads(r["data"])) if r else None

    def is_active(self, sid: str) -> bool:
        r = self.conn.execute("SELECT active FROM subjects WHERE id=?", (sid,)).fetchone()
        return bool(r and r["active"])

    def first_seen_map(self) -> dict[str, str]:
        return {r["id"]: r["first_seen"] for r in self.conn.execute("SELECT id, first_seen FROM subjects")}

    def new_since(self, ts: str) -> list[Subject]:
        rows = self.conn.execute("SELECT data FROM subjects WHERE first_seen > ? AND active=1", (ts,))
        return [Subject.from_dict(json.loads(r["data"])) for r in rows]

    # --- fichiers (cache de parsing) ---------------------------------------------
    def file_sha(self, path: str) -> str | None:
        r = self.conn.execute("SELECT sha1 FROM files WHERE path=?", (path,)).fetchone()
        return r["sha1"] if r else None

    def file_info(self, path: str):
        return self.conn.execute("SELECT sha1, n_subjects FROM files WHERE path=?", (path,)).fetchone()

    def record_file(self, path: str, sha1: str, parser: str, n: int) -> None:
        self.conn.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)", (path, sha1, parser, n, now()))
        self.conn.commit()

    def subjects_from_file(self, source_file: str) -> list[Subject]:
        # actifs seulement : les anciennes versions (parsers précédents) restent désactivées
        rows = self.conn.execute("SELECT data FROM subjects WHERE source_file=? AND active=1", (source_file,))
        return [Subject.from_dict(json.loads(r["data"])) for r in rows]

    # --- exécutions & notifications -------------------------------------------
    def _add_run_kind(self) -> None:
        """Bases créées avant la colonne « kind » : l'ajoute et classe les lignes existantes."""
        if any(c["name"] == "kind" for c in self.conn.execute("PRAGMA table_info(runs)")):
            return
        self.conn.execute("ALTER TABLE runs ADD COLUMN kind TEXT")
        self.conn.execute("UPDATE runs SET kind = CASE WHEN n_new > n_updated THEN 'manuel' ELSE 'recalcul' END")
        self.conn.commit()

    def record_run(self, n_total: int, new: list[str], updated: list[str], collected: bool = False) -> None:
        """Types : « collecte » (tâche planifiée), « manuel » (sujets ajoutés hors de la tâche) ou
        « recalcul » (base reconstruite : un texte corrigé peut recevoir un nouvel identifiant, donc
        quelques faux nouveaux, mais les modifications y dominent)."""
        kind = "collecte" if collected else "manuel" if len(new) > len(updated) else "recalcul"
        self.conn.execute("INSERT INTO runs (ts, n_total, n_new, n_updated, new_ids, kind) VALUES (?,?,?,?,?,?)",
                          (now(), n_total, len(new), len(updated), json.dumps(new), kind))
        self.conn.commit()

    def runs(self, limit: int = 20, rebuilds: bool = True) -> list[dict]:
        """Dernières exécutions ; `rebuilds=False` écarte les recalculs, qui n'apportent pas d'offres."""
        where = "" if rebuilds else "WHERE kind <> 'recalcul' "
        return [dict(r) for r in self.conn.execute(f"SELECT * FROM runs {where}ORDER BY id DESC LIMIT ?", (limit,))]

    def pending_runs(self) -> tuple[int, set[str]]:
        """(dernière exécution, sujets nouveaux depuis la dernière notification). Une collecte
        interrompue avant ses notifications est ainsi rattrapée à la suivante."""
        runs = self.runs(200)
        if not runs:
            return 0, set()
        r = self.conn.execute("SELECT value FROM meta WHERE key='last_notified_run'").fetchone()
        done = int(r["value"]) if r else runs[0]["id"] - 1  # premier passage : dernière exécution
        ids = {i for run in runs if run["id"] > done for i in json.loads(run["new_ids"] or "[]")}
        return runs[0]["id"], ids

    def mark_run_notified(self, run_id: int) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('last_notified_run', ?)", (str(run_id),))
        self.conn.commit()

    def truly_new(self, ids: set[str]) -> set[str]:
        """Écarte les offres déjà connues mais republiées : un texte modifié à la source donne un
        nouvel identifiant, et l'ancienne version (même entreprise, même titre) devient inactive."""
        old = {normalize(f"{r['company']} {r['title']}") for r in
               self.conn.execute("SELECT id, company, title FROM subjects WHERE active=0") if r["id"] not in ids}
        return {r["id"] for r in self.conn.execute("SELECT id, company, title FROM subjects WHERE active=1")
                if r["id"] in ids and normalize(f"{r['company']} {r['title']}") not in old}

    def already_notified(self, profile: str) -> set[str]:
        return {r["subject_id"] for r in
                self.conn.execute("SELECT subject_id FROM notified WHERE profile=?", (profile,))}

    def mark_notified(self, profile: str, ids: list[str]) -> None:
        self.conn.executemany("INSERT OR IGNORE INTO notified VALUES (?,?,?)", [(profile, i, now()) for i in ids])
        self.conn.commit()

    # --- suivi des candidatures ---------------------------------------------------
    def applications(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM applications ORDER BY updated_at DESC")]

    def application(self, sid: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM applications WHERE subject_id=?", (sid,)).fetchone()
        return dict(r) if r else None

    def save_application(self, sid: str, status: str, applied_at: str | None, follow_up: str | None,
                         note: str = "") -> dict:
        self.conn.execute("INSERT OR REPLACE INTO applications VALUES (?,?,?,?,?,?)",
                          (sid, status, applied_at, follow_up, note, now()))
        self.conn.commit()
        self.backup_applications()
        return self.application(sid)

    def delete_application(self, sid: str) -> bool:
        n = self.conn.execute("DELETE FROM applications WHERE subject_id=?", (sid,)).rowcount
        self.conn.commit()
        self.backup_applications()
        return n > 0

    def move_application(self, old: str, new: str) -> None:
        """Rattache le suivi à la nouvelle version d'un sujet (texte modifié à la source)."""
        self.conn.execute("UPDATE OR IGNORE applications SET subject_id=? WHERE subject_id=?", (new, old))
        self.conn.commit()
        self.backup_applications()

    def backup_applications(self) -> None:
        """Copie du suivi en JSON (écrite d'un bloc : jamais de fichier à moitié écrit)."""
        if not self.backup:
            return
        self.backup.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.backup.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.applications(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.backup)

    def restore_applications(self) -> int:
        """Base recréée (table vide) : reprend la sauvegarde. Sans effet s'il y a déjà un suivi."""
        if not self.backup or not self.backup.exists() or self.applications():
            return 0
        rows = json.loads(self.backup.read_text(encoding="utf-8"))
        cols = ("subject_id", "status", "applied_at", "follow_up", "note", "updated_at")
        self.conn.executemany("INSERT OR IGNORE INTO applications VALUES (?,?,?,?,?,?)",
                              [tuple(r[c] for c in cols) for r in rows])
        self.conn.commit()
        return len(rows)
