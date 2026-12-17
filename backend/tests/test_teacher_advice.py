"""Conseils à l'enseignant (lot S2 bis) : difficulté partagée, aides prêtes à l'emploi, décision, effet."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update


@pytest.fixture(scope="module")
def env(seeded_db):
    from app import models as m
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from app.tenancy import settings as st

    with session_factory(seeded_db)() as db:
        crs = db.scalar(select(m.Course).where(m.Course.code == "CRS-MATH-3A"))
        mis = db.scalar(select(m.Misconception).where(m.Misconception.code == "M02"))
        a, b = (db.scalar(select(m.User).where(m.User.code == c)) for c in ("U-S-A", "U-S-B"))
        # Deux élèves sur trois gardent l'erreur M02 (sens de l'inégalité) : difficulté partagée.
        db.execute(update(m.Diagnostic).where(m.Diagnostic.misconception_id == mis.id).values(status="confirmed"))
        db.add(m.Diagnostic(student_id=a.id, course_id=crs.id, misconception_id=mis.id, status="confirmed",
                            confidence="high"))
        st.put(db, "institution", str(crs.institution_id), "teacher_advice.min_students", 2)
        st.put(db, "institution", str(crs.institution_id), "teacher_advice.threshold", 0.5)
        db.commit()
        ids = {"mis": mis.id, "a": a.id, "b": b.id}
    yield TestClient(app), ids, seeded_db
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username):
    tok = client.post("/api/auth/login", json={"username": username, "password": "demo"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_shared_difficulty_gives_one_advice_with_ready_aids(env):
    client, _, _ = env
    prof = login(client, "martin")
    card = client.get("/api/home", headers=prof).json()["classes"][0]
    assert card["advice_open"] == 1
    adv = client.get("/api/courses/CRS-MATH-3A/advice", headers=prof).json()["open"]
    assert len(adv) == 1 and adv[0]["target"] == "M02" and adv[0]["students"] == 2
    assert round(adv[0]["share_at_open"], 2) == 0.67
    kinds = [x["id"] for x in adv[0]["aids"]]
    assert kinds[0] == "reexpliquer" and "groupes" in kinds and "remediation" in kinds
    assert {s["name"] for s in adv[0]["concerned"]} and len(adv[0]["others"]) == 1
    assert client.get("/api/courses/CRS-MATH-3A/advice", headers=login(client, "ines")).status_code == 403


def test_teacher_assigns_the_remediation_then_sees_the_effect(env):
    from app import models as m
    from app.db import session_factory

    client, ids, url = env
    prof = login(client, "martin")
    adv = client.get("/api/courses/CRS-MATH-3A/advice", headers=prof).json()["open"][0]
    bad = client.post(f"/api/courses/CRS-MATH-3A/advice/{adv['id']}/decision", headers=prof,
                      json={"decision": "accept", "aid": "nimporte"})
    assert bad.status_code == 422
    r = client.post(f"/api/courses/CRS-MATH-3A/advice/{adv['id']}/decision", headers=prof,
                    json={"decision": "accept", "aid": "remediation", "note": "Reprise au tableau jeudi"}).json()
    assert r == {"status": "accepted", "assigned": 2}
    assert client.get("/api/students/me/next", headers=login(client, "ines")).json()["kind"] == "remediation"
    out = client.get("/api/courses/CRS-MATH-3A/advice", headers=prof).json()
    assert out["open"] == [] and round(out["followed"][0]["effect"]["before"], 2) == 0.67
    # Les deux élèves surmontent l'erreur : l'effet mesuré tombe à 0, et aucun conseil ne réapparaît.
    with session_factory(url)() as db:
        db.query(m.Diagnostic).filter(m.Diagnostic.misconception_id == ids["mis"]).update({"status": "resolved"})
        db.commit()
    out = client.get("/api/courses/CRS-MATH-3A/advice", headers=prof).json()
    assert out["followed"][0]["effect"]["now"] == 0 and out["open"] == []
    assert client.post(f"/api/courses/CRS-MATH-3A/advice/{adv['id']}/decision", headers=prof,
                       json={"decision": "dismiss"}).status_code == 409


def test_demo_command_makes_the_badge_appear(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services import teacher_advice as ta
    from app.services.seed import reset_demo

    with session_factory(seeded_db)() as db:
        reset_demo(db)
        assert "1 difficulté" in ta.demo(db)[0]
        assert "1 difficulté" in ta.demo(db)[0]  # relancer ne change rien
    client = TestClient(app)
    assert client.get("/api/home", headers=login(client, "martin")).json()["classes"][0]["advice_open"] == 1
    with session_factory(seeded_db)() as db:
        reset_demo(db)
