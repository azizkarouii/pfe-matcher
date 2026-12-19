"""Suivi des candidatures : règles de dates, relance due, routes de l'API (base temporaire)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from pfe_matcher.schema import Subject
from pfe_matcher.store import Store
from pfe_matcher.tracking import is_due, next_state

TODAY = date(2026, 12, 18)


def subj(title, desc="d"):
    return Subject(company="ACME", title=title, description=desc, campaign="2026-2027").finalize()


def test_sent_sets_dates_and_keeps_them():
    s = next_state("envoye", today=TODAY)
    assert s == {"status": "envoye", "applied_at": "2026-12-18", "follow_up": "2026-12-28"}
    # nouvelle sauvegarde (ex. note modifiée) : la relance choisie à la main est conservée
    kept = next_state("envoye", s | {"follow_up": "2027-01-05"}, today=date(2026, 12, 20))
    assert kept["applied_at"] == "2026-12-18" and kept["follow_up"] == "2027-01-05"
    # date d'envoi corrigée : la relance suit
    moved = next_state("envoye", s, today=TODAY, applied_at="2026-12-10")
    assert moved["follow_up"] == "2026-12-20"


def test_follow_up_answer_and_reset():
    sent = next_state("envoye", today=TODAY)
    relance = next_state("relance", sent, today=date(2026, 12, 29))
    assert relance["applied_at"] == "2026-12-18" and relance["follow_up"] == "2027-01-08"
    # réenregistrer garde la date ; une nouvelle relance faite la repousse
    assert next_state("relance", relance, today=date(2027, 1, 9))["follow_up"] == "2027-01-08"
    assert next_state("relance", relance, today=date(2027, 1, 9), reset=True)["follow_up"] == "2027-01-19"
    assert next_state("reponse", relance, today=TODAY)["follow_up"] is None
    assert next_state("refus", relance, today=TODAY)["applied_at"] == "2026-12-18"
    assert next_state("a_postuler", relance, today=TODAY) == {"status": "a_postuler", "applied_at": None, "follow_up": None}


def test_invalid_input():
    with pytest.raises(ValueError):
        next_state("gagne", today=TODAY)
    with pytest.raises(ValueError):
        next_state("envoye", today=TODAY, applied_at="18/12/2026")


def test_due():
    sent = next_state("envoye", today=TODAY)
    assert not is_due(sent, TODAY)
    assert is_due(sent, date(2026, 12, 28))
    assert not is_due(next_state("reponse", sent, today=TODAY), date(2027, 1, 30))


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = Store(tmp_path / "t.sqlite")
    monkeypatch.setattr(api_main, "store", store)
    return TestClient(api_main.app), store


def test_api_crud(client):
    c, store = client
    a = subj("Chatbot RAG")
    store.upsert([a])
    assert c.put("/applications/inconnu", json={"status": "envoye"}).status_code == 404
    assert c.put(f"/applications/{a.id}", json={"status": "gagne"}).status_code == 422

    r = c.put(f"/applications/{a.id}", json={"status": "envoye", "note": " mail à rh@acme.tn "}).json()
    assert r["label"] == "Envoyée" and r["applied_at"] and r["follow_up"] and r["note"] == "mail à rh@acme.tn"
    assert r["subject"]["title"] == "Chatbot RAG" and r["active"] and not r["due"]
    # changer de statut sans renvoyer la note la conserve
    assert c.put(f"/applications/{a.id}", json={"status": "reponse"}).json()["note"] == "mail à rh@acme.tn"

    assert [x["subject_id"] for x in c.get("/applications").json()] == [a.id]
    assert c.delete(f"/applications/{a.id}").status_code == 204
    assert c.delete(f"/applications/{a.id}").status_code == 404
    assert c.get("/applications").json() == []


def test_follows_new_version_of_subject(client):
    c, store = client
    old = subj("Chatbot RAG", "v1")
    store.upsert([old])
    c.put(f"/applications/{old.id}", json={"status": "envoye"})
    new = subj("Chatbot RAG", "texte modifié à la source")
    store.upsert([new])
    store.deactivate_missing({new.id})
    [row] = c.get("/applications").json()
    assert row["subject_id"] == new.id and row["active"] and row["status"] == "envoye"


def test_backup_restores_a_rebuilt_database(tmp_path, monkeypatch):
    from pfe_matcher import config
    db, copy = tmp_path / "p.sqlite", tmp_path / "suivi" / "candidatures.json"
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(config, "APPLICATIONS_BACKUP", copy)
    store = Store(db)
    store.save_application("a", "envoye", "2026-12-18", "2026-12-28", "note é")
    store.save_application("b", "a_postuler", None, None)
    store.delete_application("b")
    store.conn.close()
    db.unlink()
    again = Store(db)
    [row] = again.applications()
    assert row["subject_id"] == "a" and row["note"] == "note é" and row["follow_up"] == "2026-12-28"
    again.delete_application("a")  # suivi vidé volontairement : il ne doit pas revenir
    assert Store(db).applications() == []


def test_only_the_main_database_is_backed_up(tmp_path):
    store = Store(tmp_path / "autre.sqlite")
    store.save_application("a", "envoye", None, None)
    assert store.backup is None


def test_follow_up_mail_uses_the_tracked_date(client, monkeypatch):
    from pfe_matcher import apply
    from pfe_matcher.cv_parser import CVProfile
    c, store = client
    s = subj("Chatbot RAG", "Contact : rh@acme.tn")
    store.upsert([s])
    c.put(f"/applications/{s.id}", json={"status": "envoye", "applied_at": "2026-12-03"})
    prompts = []
    monkeypatch.setitem(apply.PROVIDERS, "gemini",
                        (lambda p: prompts.append(p) or {"objet": "Relance", "corps": "Bonjour"}, lambda: "g"))
    monkeypatch.setattr(api_main, "_pick_cv", lambda f, lang: ("cv.pdf", b"", True))
    monkeypatch.setattr(api_main, "_parsed", lambda n, d: CVProfile(name="cv", text="", skills=["Python"]))
    r = c.post(f"/subjects/{s.id}/mail", data={"provider": "gemini", "follow_up": "true"}).json()
    assert r["follow_up"] and r["to"] == "rh@acme.tn"
    assert "RELANCE" in prompts[-1] and "le 03/12/2026" in prompts[-1]
    assert not c.post(f"/subjects/{s.id}/mail", data={"provider": "gemini"}).json()["follow_up"]
    assert "RELANCE" not in prompts[-1]
    c.post(f"/subjects/{s.id}/mail", data={"provider": "gemini", "follow_up": "true", "language": "en"})
    assert "on 3 December 2026" in prompts[-1]


def test_store_serves_parallel_requests(tmp_path):
    """L'API lit la base depuis plusieurs threads : aucun sujet existant ne doit manquer."""
    from concurrent.futures import ThreadPoolExecutor
    store = Store(tmp_path / "t.sqlite")
    subjects = [subj(f"Sujet {i}", desc=f"description {i}") for i in range(50)]
    store.upsert(subjects)
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(lambda s: (store.get(s.id), len(store.subjects())), subjects * 20))
    assert all(g and g.id == s.id and n == 50 for (g, n), s in zip(got, subjects * 20))
