"""Deux modes du tuteur : après le cours (préparation, progression du chapitre) et après un contrôle (parcours
centré sur les lacunes révélées par la note)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.services import demo_moodle
from app.services import remediation as rem


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")  # Inès : 7/20 au contrôle n°2
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_gaps_skip_strengths_unless_the_grade_contradicts_the_tutor():
    weak, strong, contradicted = rem.gaps(["a", "b", "c"], {"a": "mastered", "b": "in_progress", "c": "fragile"})
    assert weak == ["c", "b"] and strong == ["a"] and not contradicted
    weak, strong, contradicted = rem.gaps(["a", "b"], {"a": "mastered", "b": "mastered"})
    assert weak == ["a", "b"] and strong == [] and contradicted


def test_steps_start_from_the_students_own_mistake(pack):
    # Erreur type M06 (compétence C3) en cours : on commence par les exercices de son intervention.
    steps = rem.steps_for(pack, "C3", "fragile", {"M06": "active"}, set(), contradicted=False)
    assert steps[0]["kind"] == "target" and steps[0]["activity"] == "E05"
    assert steps[-1]["kind"] == "check" and len({s["activity"] for s in steps}) == len(steps) <= 4
    # Erreur type M02 déjà corrigée (C5) : un exercice qui la fait ressortir, pour voir si elle revient.
    steps = rem.steps_for(pack, "C5", "in_progress", {"M02": "past"}, set(), contradicted=False)
    assert steps[0]["kind"] == "recheck" and "M02" in pack.activities[steps[0]["activity"]].discriminates
    # Rien de connu : un exercice discriminant pour trouver l'erreur, puis entraînement et vérification.
    steps = rem.steps_for(pack, "C3", "fragile", {}, set(), contradicted=False)
    assert [s["kind"] for s in steps][0] == "diagnose" and [s["kind"] for s in steps][-1] == "check"
    assert "practice" in [s["kind"] for s in steps]


def test_after_a_test_the_tutor_only_proposes_the_gap_steps(client):
    h = login(client, "ines")
    rec = next(g for g in client.get("/api/grades/me", headers=h).json()["grades"] if g["below"])
    plan = client.get(f"/api/grades/me/{rec['id']}", headers=h).json()
    assert plan["mode"] == "after_test" and plan["parts"] and plan["next"]
    kinds = [s["kind"] for p in plan["parts"] for s in p["steps"]]
    assert set(kinds) <= {"diagnose", "target", "recheck", "practice", "check"} and "check" in kinds
    assert all(p["steps"][-1]["kind"] == "check" for p in plan["parts"] if p["steps"])
    # Inès réussissait ces compétences en exercice : la note contredit le tuteur, tout est repris.
    assert plan["contradicted"] and plan["strengths"] == []

    nxt = client.get(f"/api/grades/me/{rec['id']}/next", headers=h).json()
    assert nxt["mode"] == "after_test" and nxt["activity"] == plan["next"]["activity"]
    assert nxt["kind"] == "remediation" and "contrôle" in nxt["why"]
    en = client.get(f"/api/grades/me/{rec['id']}/next", headers={**h, "Accept-Language": "en"}).json()
    assert "test" in en["why"]
    # Pendant ce parcours, « exercice suivant ? » demandé au tuteur donne l'étape du parcours.
    ask = client.post("/api/tutor/ask", headers=h, json={
        "activity": nxt["activity"], "attempt_id": "00000000-0000-4000-8000-000000000001",
        "message": "exercice suivant", "record": rec["id"]}).json()
    if ask.get("next"):
        assert ask["next"]["mode"] == "after_test" and ask["next"]["activity"] == nxt["activity"]

    # Après le cours : la progression du chapitre, sans rapport avec le contrôle.
    course = client.get("/api/students/me/next", headers=h).json()
    assert course["mode"] == "after_course"


def test_parent_guide_explains_the_two_modes(client, seeded_db):
    from app.db import session_factory
    from app.services import demo_parents

    with session_factory(seeded_db)() as db:
        demo_parents.add(db)
        db.commit()
    mum = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=mum).json()["children"][0]["id"]
    out = client.post(f"/api/parent/children/{kid}/explain", headers=mum, json={"topic": "tutor"}).json()
    assert "Après le cours" in out["answer"] and "lacunes" in out["answer"]


def test_default_course_is_one_with_neorys_exercises(client, seeded_db):
    """Avec les autres matières (sans chapitre NEORYS), « M'exercer » ouvre toujours la matière qui a des exercices."""
    from app.db import session_factory
    from app.services import demo_subjects

    with session_factory(seeded_db)() as db:
        demo_subjects.add(db)
        db.commit()
    h = login(client, "ines")
    assert client.get("/api/analysis/activities", headers=h).status_code == 200
    assert client.get("/api/students/me/next", headers=h).json()["mode"] == "after_course"


def test_after_a_test_the_capsule_on_the_resisting_mistake_is_offered(client, seeded_db):
    """Tom (9/20) a l'erreur type M02 en cours : la capsule validée qui la reprend lui est proposée pendant le
    parcours après le contrôle (docs/28), puis on peut la revoir depuis le dossier « Cours »."""
    from app.db import session_factory
    from app.services import demo_capsule

    h = login(client, "tom")
    low = next(g for g in client.get("/api/grades/me", headers=h).json()["grades"] if g["below"])
    assert client.get(f"/api/students/me/capsules/after-test/{low['id']}", headers=h).json()["capsule"] is None
    with session_factory(seeded_db)() as db:
        demo_capsule.prepare(db, "tom")  # capsule M02 validée, erreur M02 qui résiste
        db.commit()
    offer = client.get(f"/api/students/me/capsules/after-test/{low['id']}", headers=h).json()["capsule"]
    assert offer and offer["course"] and not offer["again"]
    # un autre élève ne peut pas interroger la note de Tom
    assert client.get(f"/api/students/me/capsules/after-test/{low['id']}",
                      headers=login(client, "ines")).status_code == 404
    assert client.get("/api/students/me/capsules", headers=h).json()["capsules"] == []
    payload = {"type": "capsule:resultat", "statut": "terminee", "decision": "valide",
               "quiz": {"score": 4, "total": 5}, "erreurs_dominantes": [], "certitudes_erronees": 0}
    r = client.post(f"/api/students/me/capsules/{offer['id']}/results?course={offer['course']}", headers=h,
                    json={"payload": payload})
    assert r.status_code == 201, r.text
    # réussie : elle ne revient pas après le contrôle, et elle est rangée dans « Mes capsules »
    assert client.get(f"/api/students/me/capsules/after-test/{low['id']}", headers=h).json()["capsule"] is None
    mine = client.get(f"/api/students/me/capsules?course={offer['course']}", headers=h).json()["capsules"]
    assert [(c["id"], c["decision"], c["passages"]) for c in mine] == [(offer["id"], "valide", 1)]
