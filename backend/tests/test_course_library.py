"""Dossier « Cours » de l'élève : matière, sous-dossier par prof, documents rendus visibles par le prof."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.main import app

    return TestClient(app)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _resources(client, prof):
    r = client.get("/api/courses/CRS-MATH-3A/resources", headers=prof)
    assert r.status_code == 200, r.text
    return {x["title"]: x for x in r.json()["resources"]}


def test_documents_are_hidden_until_the_teacher_shows_them(client):
    ines, prof = login(client, "ines"), login(client, "martin")
    res = _resources(client, prof)
    cours = next(x for t, x in res.items() if t.startswith("Cours"))
    test = next(x for t, x in res.items() if t.startswith("Contrôle"))
    assert not cours["student_visible"] and not test["student_visible"]

    lib = client.get("/api/me/library", headers=ines).json()["subjects"]
    maths = next(s for s in lib if s["code"] == "CRS-MATH-3A")
    assert maths["documents"] == 0 and maths["teachers"]

    r = client.put(f"/api/courses/CRS-MATH-3A/resources/{cours['id']}/students", json={"visible": True}, headers=prof)
    assert r.status_code == 200 and r.json()["student_visible"]
    try:
        sub = client.get("/api/me/library/CRS-MATH-3A", headers=ines).json()
        docs = [d for f in sub["folders"] for d in f["documents"]]
        assert [d["id"] for d in docs] == [cours["id"]]
        folder = next(f for f in sub["folders"] if f["documents"])
        assert folder["teacher"] == "Mme Martin (fictif)"
        f = client.get(f"/api/me/library/files/{cours['id']}", headers=ines)
        assert f.status_code == 200 and len(f.content) > 0
        assert "filename*=UTF-8''" in f.headers["content-disposition"]
        # Le sujet de contrôle reste caché.
        assert client.get(f"/api/me/library/files/{test['id']}", headers=ines).status_code == 404
        # Un élève d'une autre classe n'y a pas accès.
        assert client.get(f"/api/me/library/files/{cours['id']}", headers=login(client, "lea")).status_code == 404
        assert client.get("/api/me/library/CRS-MATH-3A", headers=login(client, "lea")).status_code == 404
    finally:
        client.put(f"/api/courses/CRS-MATH-3A/resources/{cours['id']}/students", json={"visible": False}, headers=prof)


def test_library_is_for_students(client):
    assert client.get("/api/me/library", headers=login(client, "martin")).status_code == 403
