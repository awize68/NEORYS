"""Sous-dossiers d'un dossier de matière : créés et rangés par l'enseignant, vus par l'élève."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username):
    tok = client.post("/api/auth/login", json={"username": username, "password": "demo"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_teacher_organises_the_folder_and_student_sees_the_same_tree(client):
    prof, base = login(client, "martin"), "/api/courses/CRS-MATH-3A"
    algebre = client.post(f"{base}/sections", headers=prof, json={"title": " Algèbre "}).json()["id"]
    geo = client.post(f"{base}/sections", headers=prof, json={"title": "Géométrie"}).json()["id"]
    assert client.post(f"{base}/sections", headers=prof, json={"title": "algèbre"}).status_code == 409
    out = client.get(f"{base}/chapters", headers=prof).json()
    assert [s["title"] for s in out["sections"]] == ["Algèbre", "Géométrie"]
    ch = out["chapters"][0]["code"]
    # Ranger le chapitre dans « Algèbre », puis réordonner et renommer les sous-dossiers.
    moved = client.patch(f"{base}/chapters/{ch}", headers=prof, json={"section": algebre}).json()["chapters"][0]
    assert moved["section"] == algebre
    secs = client.patch(f"{base}/sections/{geo}", headers=prof, json={"move": -1, "title": "Géométrie plane"})
    assert [s["title"] for s in secs.json()["sections"]] == ["Géométrie plane", "Algèbre"]
    # L'élève voit le sous-dossier qui contient un chapitre publié, pas le sous-dossier vide.
    tile = client.get("/api/home", headers=login(client, "ines")).json()["subjects"][0]
    assert [s["title"] for s in tile["sections"]] == ["Algèbre"] and tile["chapters"][0]["section"] == algebre
    # Un sous-dossier qui contient des chapitres n'est jamais supprimé ; vide, il peut l'être.
    assert client.delete(f"{base}/sections/{algebre}", headers=prof).status_code == 409
    client.patch(f"{base}/chapters/{ch}", headers=prof, json={"section": None})
    assert client.delete(f"{base}/sections/{algebre}", headers=prof).status_code == 200
    assert [s["title"] for s in client.get(f"{base}/chapters", headers=prof).json()["sections"]] == ["Géométrie plane"]
    # Un élève ne gère pas les sous-dossiers.
    assert client.post(f"{base}/sections", headers=login(client, "ines"), json={"title": "X"}).status_code == 403
