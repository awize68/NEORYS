"""Relevé de notes de l'espace Vie de classe : par matière, moyenne de l'élève et de la classe, pas de rang."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.services import demo_moodle, demo_parents, demo_subjects


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")  # notes : Inès 7 et 12, Tom 9 et 11, Sami 13,5 et 15
        demo_parents.add(db)
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_student_report_groups_grades_by_subject(client):
    r = client.get("/api/grades/me/report", headers=login(client, "ines"))
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["max"] == 20 and rep["pass_mark"] == 10 and rep["class_average"]
    graded = [s for s in rep["subjects"] if s["grades"]]
    assert len(graded) == 1
    maths = graded[0]
    assert [g["score"] for g in maths["grades"]] == [12, 7]  # du plus ancien au plus récent
    assert maths["neorys"] and maths["average"] == 9.5 and rep["average"] == 9.5
    assert maths["class_average"] == round((9.5 + 10 + 14.25) / 3, 2)
    low = next(g for g in maths["grades"] if g["score"] == 7)
    assert low["below"] and not low["done"] and low["class_average"] == round((7 + 9 + 13.5) / 3, 1)
    assert "rank" not in maths and "rank" not in rep
    assert "progress" not in low  # l'élève a le lien vers son parcours, pas besoin de l'avancement ici


def test_parent_report_shows_revision_progress(client):
    h = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    rep = client.get(f"/api/parent/children/{kid}/report", headers=h).json()
    assert rep["display_name"] == "Inès (élève A)"
    low = next(g for s in rep["subjects"] for g in s["grades"] if g["score"] == 7)
    assert low["progress"]["total"] > 0


def test_report_needs_consent_and_role(client):
    h = login(client, "karim.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    assert client.get(f"/api/parent/children/{kid}/report", headers=h).status_code == 403
    assert client.get("/api/grades/me/report", headers=login(client, "martin")).status_code == 403
    # Un parent ne voit pas le relevé d'un enfant qui n'est pas le sien.
    other = login(client, "julie.martin@exemple.fr")
    assert client.get(f"/api/parent/children/{kid}/report", headers=other).status_code in (403, 404)


def test_all_subjects_of_the_class_appear(client, seeded_db):
    from app.db import session_factory

    with session_factory(seeded_db)() as db:
        demo_subjects.add(db)
        demo_subjects.add(db)  # relancer ne double rien
        db.commit()
    rep = client.get("/api/grades/me/report", headers=login(client, "ines")).json()
    labels = [s["label"] for s in rep["subjects"]]
    assert len(labels) == 6 and "Français" in labels and "Mathématiques" in labels
    fr = next(s for s in rep["subjects"] if s["label"] == "Français")
    assert not fr["neorys"] and fr["teacher"] == "Mme Haddad (fictif)"
    assert [g["score"] for g in fr["grades"]] == [11, 8.5]
    # Moyenne générale : moyenne des moyennes des matières (sans coefficient).
    avgs = [s["average"] for s in rep["subjects"]]
    assert rep["average"] == round(sum(avgs) / len(avgs), 2)
    # Parent : pas d'avancement de révision pour une matière hors NEORYS.
    h = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    prep = client.get(f"/api/parent/children/{kid}/report", headers=h).json()
    low_fr = next(g for s in prep["subjects"] if s["label"] == "Français" for g in s["grades"] if g["below"])
    assert "progress" not in low_fr
