"""Tableau de bord unique (lot S2) : Classe → Matière → Chapitres, publication des chapitres."""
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


def login(client, username, password="demo"):
    tok = client.post("/api/auth/login", json={"username": username, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_teacher_sees_one_card_per_class_and_subject(client):
    h = client.get("/api/home", headers=login(client, "martin")).json()
    assert h["role"] == "teacher"
    card = h["classes"][0]
    assert card["subject"]["label"] == "Mathématiques" and card["group"]["label"] == "3e A (démo)"
    assert card["students"] == 3 and card["chapters"][0]["status"] == "published"


def test_student_sees_subject_tiles_with_published_chapters(client):
    h = client.get("/api/home", headers=login(client, "ines")).json()
    assert h["role"] == "student" and h["subjects"][0]["teacher"].startswith("Mme Martin")
    assert [c["code"] for c in h["subjects"][0]["chapters"]] == ["maths-equations-inequations-1"]


def test_unpublished_chapter_is_hidden_from_students_then_shown_when_published(client):
    prof, ines = login(client, "martin"), login(client, "ines")
    url = "/api/courses/CRS-MATH-3A/chapters/maths-equations-inequations-1"
    assert client.patch(url, headers=prof, json={"status": "to_validate"}).status_code == 200
    assert client.get("/api/home", headers=ines).json()["subjects"][0]["chapters"] == []
    assert client.get("/api/students/me/progress", headers=ines).json()["chapters"] == []
    # L'enseignante, elle, voit toujours le chapitre dans le profil de l'élève.
    assert client.patch(url, headers=prof, json={"status": "bogus"}).status_code == 422
    assert client.patch(url, headers=ines, json={"status": "published"}).status_code == 403
    r = client.patch(url, headers=prof, json={"status": "published"}).json()
    assert r["chapters"][0]["status"] == "published" and r["chapters"][0]["published_at"]
    assert len(client.get("/api/home", headers=ines).json()["subjects"][0]["chapters"]) == 1


def test_school_built_without_ent_gives_a_complete_path(client):
    """Un établissement monté par le module Administration : le prof ajoute et publie un chapitre, l'élève le voit."""
    admin = login(client, "admin")
    g = client.post("/api/administration/groups", headers=admin, json={"label": "4e D", "level": "4e"}).json()
    t = client.post("/api/administration/users", headers=admin,
                    json={"display_name": "Ana Lima", "role": "teacher"}).json()
    s = client.post("/api/administration/users", headers=admin,
                    json={"display_name": "Rui Costa", "role": "student", "group_id": g["id"]}).json()
    c = client.post("/api/administration/courses", headers=admin,
                    json={"group_id": g["id"], "discipline": "mathematiques", "teacher_ids": [t["user_id"]]}).json()
    prof, eleve = login(client, t["username"], t["code"]), login(client, s["username"], s["code"])
    chs = client.get(f"/api/courses/{c['code']}/chapters", headers=prof).json()
    assert [x["status"] for x in chs["chapters"]] == ["draft"]
    assert [x["code"] for x in chs["available"]] == ["maths-symetrie-axiale-6e"]  # autre chapitre chargé
    assert client.get("/api/home", headers=eleve).json()["subjects"][0]["chapters"] == []
    client.patch(f"/api/courses/{c['code']}/chapters/{chs['chapters'][0]['code']}", headers=prof,
                 json={"status": "published"})
    tile = client.get("/api/home", headers=eleve).json()["subjects"][0]
    assert tile["subject"]["label"] == "Mathématiques" and len(tile["chapters"]) == 1
    nxt = client.get(f"/api/students/me/next?course={c['code']}", headers=eleve)
    assert nxt.status_code == 200
