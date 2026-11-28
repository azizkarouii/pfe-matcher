"""Tests de l'API consommée par le front (sur la base locale, s'il y a des sujets)."""
import pytest
from fastapi.testclient import TestClient

from api.main import app, store

client = TestClient(app)
pytestmark = pytest.mark.skipif(not store.subjects(), reason="base vide : lancer `python -m pfe_matcher ingest`")


def test_meta_and_subjects():
    m = client.get("/meta").json()
    assert m["total"] > 0 and m["campaigns"]
    page = client.get("/subjects", params={"campaign": m["campaigns"][0], "limit": 5}).json()
    assert page["total"] > 0 and len(page["items"]) <= 5
    sid = page["items"][0]["id"]
    assert client.get(f"/subjects/{sid}").json()["id"] == sid


def test_sources_and_evaluation():
    assert any(s["nature"] == "periodique" for s in client.get("/sources").json())
    assert "available" in client.get("/evaluation").json()
