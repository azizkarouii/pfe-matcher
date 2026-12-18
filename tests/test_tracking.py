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
