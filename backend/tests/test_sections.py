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


def test_classes_of_the_same_level_share_the_teachers_folders_and_publish_separately(client):

    admin, prof = login(client, "admin"), login(client, "martin")
    me = client.get("/api/auth/me", headers=prof).json()
    g = client.post("/api/administration/groups", headers=admin, json={"label": "3e B", "level": "3e"}).json()
    c = client.post("/api/administration/courses", headers=admin,
                    json={"group_id": g["id"], "discipline": "mathematiques", "teacher_ids": [me["id"]]}).json()
    base = "/api/courses/CRS-MATH-3A"
    sec = client.post(f"{base}/sections", headers=prof, json={"title": "Analyse"}).json()["id"]
    # Même progression vue depuis la nouvelle classe : même sous-dossier, même chapitre, en brouillon pour 3e B.
    other = client.get(f"/api/courses/{c['code']}/chapters", headers=prof).json()
    assert other["plan"]["id"] == client.get(f"{base}/chapters", headers=prof).json()["plan"]["id"]
    assert any(s["id"] == sec for s in other["sections"])
    ch = other["chapters"][0]
    assert ch["status"] == "draft" and ch["classes"]["CRS-MATH-3A"]["status"] == "published"
    assert {x["code"] for x in other["classes"]} == {"CRS-MATH-3A", c["code"]}
    # Publier pour une seule classe, puis pour toutes.
    url = f"/api/courses/{c['code']}/chapters/{ch['code']}"
    client.patch(url, headers=prof, json={"status": "draft", "classes": ["CRS-MATH-3A"]})
    st = client.get(f"{base}/chapters", headers=prof).json()["chapters"][0]["classes"]
    assert st["CRS-MATH-3A"]["status"] == "draft" and st[c["code"]]["status"] == "draft"
    client.patch(url, headers=prof, json={"status": "published"})
    st = client.get(f"{base}/chapters", headers=prof).json()["chapters"][0]["classes"]
    assert {v["status"] for v in st.values()} == {"published"}
    assert client.patch(url, headers=prof, json={"status": "published", "classes": ["X"]}).status_code == 404
    # « Mes classes » : les deux classes pointent vers la même progression.
    cards = client.get("/api/home", headers=prof).json()["classes"]
    assert len({x["plan"]["id"] for x in cards if x["subject"]["code"] == "mathematiques"}) == 1


def test_a_document_is_uploaded_once_for_the_chosen_classes(client):
    prof = login(client, "martin")
    other = next(c for c in client.get("/api/home", headers=prof).json()["classes"] if c["code"] != "CRS-MATH-3A")
    up = lambda name, data, **form: client.post(  # noqa: E731
        "/api/courses/CRS-MATH-3A/resources", headers=prof, data=form,
        files={"file": (name, data, "text/markdown")})
    # Par défaut : toutes les classes de la progression ; le document apparaît aussi en 3e B, sans copie.
    r = up("partage.md", b"# Cours\n\nUne notion.\n").json()["resource"]
    assert {c["code"] for c in r["classes"]} == {"CRS-MATH-3A", other["code"]}
    seen = client.get(f"/api/courses/{other['code']}/resources", headers=prof).json()
    assert r["id"] in {x["id"] for x in seen["resources"]} and len(seen["classes"]) == 2
    again = client.post(f"/api/courses/{other['code']}/resources", headers=prof,
                        files={"file": ("partage.md", b"# Cours\n\nUne notion.\n", "text/markdown")}).json()
    assert again["created"] is False and again["resource"]["id"] == r["id"]
    # Seulement pour 3e A : invisible depuis 3e B.
    r2 = up("seulement-a.md", b"# Autre\n\nTexte.\n", classes="CRS-MATH-3A").json()["resource"]
    seen = client.get(f"/api/courses/{other['code']}/resources", headers=prof).json()["resources"]
    assert r2["id"] not in {x["id"] for x in seen}
    assert up("x.md", b"# X\n", classes="INCONNUE").status_code == 422
    # Puis partagé avec 3e B après coup.
    out = client.put(f"/api/courses/CRS-MATH-3A/resources/{r2['id']}/classes", headers=prof,
                     json={"classes": ["CRS-MATH-3A", other["code"]]}).json()
    assert len(out["classes"]) == 2
