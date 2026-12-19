from pfe_matcher import notify
from pfe_matcher.cv_parser import CVProfile
from pfe_matcher.schema import Subject
from pfe_matcher.store import Store


def subj(title, desc="", skills=()):
    return Subject(company="ACME", title=title, description=desc, campaign="2026-2027", skills=list(skills)).finalize()


def run(store, subjects):
    new, upd = store.upsert(subjects)
    store.deactivate_missing({s.id for s in subjects})
    store.record_run(len(subjects), new, upd)


def test_only_new_subjects_are_notified(tmp_path, monkeypatch):
    store = Store(tmp_path / "t.sqlite")
    monkeypatch.setattr(notify, "profile_cvs", lambda: [tmp_path / "cv.txt"])
    monkeypatch.setattr(notify, "parse_cv", lambda p: CVProfile(name="cv", text="", skills=["Python", "Docker"]))
    old, changed = subj("Ancien parfait", "a", ["Python", "Docker"]), subj("Republié", "v1", ["Python"])
    run(store, [old, changed])
    store.mark_run_notified(store.pending_runs()[0])

    again = subj("Republié", "texte modifié", ["Python"])
    news = [subj("Nouveau A", "b", ["Python", "Java"]), subj("Nouveau B", "c", ["Python"]), subj("Nouveau C", "d", ["Java"])]
    run(store, [old, again, *news])
    run_id, ids = store.pending_runs()
    assert again.id in ids and old.id not in ids
    out = notify.compute_notifications(store, ids, top_n=2, method="exact")
    assert [(i["rank"], i["title"]) for i in out[0]["items"]] == [(1, "Nouveau B"), (2, "Nouveau A")]

    store.mark_run_notified(run_id)
    run(store, [old, again, *news])  # collecte sans nouveauté
    assert store.pending_runs()[1] == set()
    assert notify.compute_notifications(store, set(), method="exact") == []


def test_interrupted_run_is_caught_up(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    a, b = subj("A"), subj("B")
    run(store, [a]); store.mark_run_notified(store.pending_runs()[0])
    run(store, [a, b])      # notifications interrompues ici
    run(store, [a, b])
    assert store.pending_runs()[1] == {b.id}


def test_run_kinds_and_migration(tmp_path):
    """L'historique distingue les collectes des simples recalculs, y compris dans une ancienne base."""
    import sqlite3
    db = tmp_path / "ancienne.sqlite"
    old = sqlite3.connect(db)
    old.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, n_total INTEGER, "
                "n_new INTEGER, n_updated INTEGER, new_ids TEXT)")
    old.executemany("INSERT INTO runs (ts, n_total, n_new, n_updated, new_ids) VALUES ('t', 10, ?, ?, '[]')",
                    [(264, 0), (12, 420), (0, 0)])
    old.commit()
    old.close()
    store = Store(db)
    assert [r["kind"] for r in store.runs()] == ["recalcul", "recalcul", "manuel"]
    store.record_run(10, [], [], collected=True)  # collecte sans nouveauté : elle reste visible
    store.record_run(10, [], [])
    assert [r["kind"] for r in Store(db).runs(rebuilds=False)] == ["collecte", "manuel"]
