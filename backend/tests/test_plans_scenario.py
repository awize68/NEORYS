"""Scénario de Hafid : deux profs, plusieurs classes du même niveau, une nouvelle année ouverte entre-temps."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    with session_factory(seeded_db)() as db:
        reset_demo(db)
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    tok = client.post("/api/auth/login", json={"username": username, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_two_teachers_several_classes_per_level(client):
    admin = login(client, "admin")
    client.put("/api/administration/levels", headers=admin, json={"catalog": [
        {"code": "6e", "label": "Sixième", "subjects": ["mathematiques"]}]})
    # Classe créée, puis une nouvelle année ouverte, puis une autre classe du même niveau.
    a = client.post("/api/administration/groups", headers=admin, json={"label": "6e A", "level": "6e"}).json()
    client.post("/api/administration/years", headers=admin, json={"code": "2027-2028", "label": "2027-2028",
                                                                  "activate": True})
    b = client.post("/api/administration/groups", headers=admin, json={"label": "6e B", "level": "6e"}).json()
    c = client.post("/api/administration/groups", headers=admin, json={"label": "6e C", "level": "6e"}).json()
    t1, t2 = (client.post("/api/administration/users", headers=admin,
                          json={"display_name": n, "role": "teacher"}).json() for n in ("Prof Un", "Prof Deux"))
    courses = {x["group_id"]: x for x in client.get("/api/administration", headers=admin).json()["courses"]}
    for g, t in ((a, t1), (b, t1), (c, t2)):
        r = client.put(f"/api/administration/courses/{courses[g['id']]['id']}/teachers", headers=admin,
                       json={"teacher_ids": [t["user_id"]]})
        assert r.status_code == 200, r.text
    p1, p2 = login(client, t1["username"], t1["code"]), login(client, t2["username"], t2["code"])
    code = dict(zip(("6e A", "6e B", "6e C"), (courses[g["id"]]["code"] for g in (a, b, c)), strict=True))
    # Prof Un : un sous-dossier créé depuis 6e A apparaît en 6e B, malgré le changement d'année.
    client.post(f"/api/courses/{code['6e A']}/sections", headers=p1, json={"title": "Géométrie"})
    assert [s["title"] for s in client.get(f"/api/courses/{code['6e B']}/chapters", headers=p1).json()["sections"]] \
        == ["Géométrie"]
    # Prof Deux ne voit ni les classes ni les sous-dossiers de Prof Un, et inversement.
    home2 = client.get("/api/home", headers=p2).json()["classes"]
    assert [x["code"] for x in home2] == [code["6e C"]]
    assert client.get(f"/api/courses/{code['6e C']}/chapters", headers=p2).json()["sections"] == []
    assert client.get(f"/api/courses/{code['6e A']}/chapters", headers=p2).status_code == 403
    assert {x["code"] for x in client.get("/api/home", headers=p1).json()["classes"]} == {code["6e A"], code["6e B"]}
    me2 = client.get("/api/auth/me", headers=p2).json()
    assert [x["code"] for x in me2["courses"]] == [code["6e C"]]
