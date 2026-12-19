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
    assert rep["max"] == 20 and rep["pass_mark"] == 10
    graded = [s for s in rep["subjects"] if s["grades"]]
    assert len(graded) == 1
    maths = graded[0]
    assert [g["score"] for g in maths["grades"]] == [12, 7]  # du plus ancien au plus récent
    assert maths["neorys"]
    low = next(g for g in maths["grades"] if g["score"] == 7)
    assert low["below"] and not low["done"] and low["name"].startswith("Contrôle n°2")
    # Ni moyenne (élève ou classe) ni rang.
    for key in ("average", "class_average", "rank"):
        assert key not in rep and key not in maths and key not in low
    assert "progress" not in low  # l'élève a le lien vers son parcours, pas besoin de l'avancement ici


def test_parent_report_shows_revision_progress(client):
    h = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    rep = client.get(f"/api/parent/children/{kid}/report", headers=h).json()
    assert rep["display_name"] == "Inès (élève A)"
    low = next(g for s in rep["subjects"] for g in s["grades"] if g["score"] == 7)
    assert low["progress"]["total"] > 0


def test_an_evaluation_without_grade_for_the_student_still_appears(client, seeded_db):
    from sqlalchemy import delete, select

    from app import models as m
    from app.db import session_factory

    with session_factory(seeded_db)() as db:
        tom = db.scalar(select(m.User).where(m.User.username == "tom"))
        rec = db.scalar(select(m.GradeRecord).where(m.GradeRecord.student_id == tom.id).limit(1))
        item_id, score = rec.item_id, rec.score
        db.execute(delete(m.GradeRecord).where(m.GradeRecord.id == rec.id))
        db.commit()
    try:
        rep = client.get("/api/grades/me/report", headers=login(client, "tom")).json()
        missing = [g for s in rep["subjects"] for g in s["grades"] if g["score"] is None]
        assert len(missing) == 1 and missing[0]["id"] is None
    finally:
        with session_factory(seeded_db)() as db:
            db.add(m.GradeRecord(item_id=item_id, student_id=tom.id, score=score))
            db.commit()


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
    # Parent : pas d'avancement de révision pour une matière hors NEORYS.
    h = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    prep = client.get(f"/api/parent/children/{kid}/report", headers=h).json()
    low_fr = next(g for s in prep["subjects"] if s["label"] == "Français" for g in s["grades"] if g["below"])
    assert "progress" not in low_fr
