"""API : authentification, rôles, tableau de bord, fiche élève, saisie d'une réponse, LLM hors ligne."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from tests.conftest import DATA_DIR

    yield TestClient(app)
    # certains tests écrivent : on remet la base de démonstration dans son état initial
    with session_factory(seeded_db)() as db:
        reset_demo(db, DATA_DIR)


def login(client, username) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_login_and_me(client):
    h = login(client, "martin")
    me = client.get("/api/auth/me", headers=h).json()
    assert me["role"] == "teacher" and me["courses"][0]["code"] == "CRS-MATH-3A"
    assert client.post("/api/auth/login", json={"username": "martin", "password": "x"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_demo_accounts_listed(client):
    d = client.get("/api/auth/demo-accounts").json()
    assert {a["username"] for a in d["accounts"]} == {"admin", "martin", "ines", "tom", "sami", "lea", "durand"}


def test_dashboard_after_session_1(client):
    d = client.get("/api/courses/CRS-MATH-3A/dashboard?session=S1", headers=login(client, "martin")).json()
    by = {s["pseudonym"]: s for s in d["students"]}
    assert by["Inès"]["mastery"]["C2"] == "fragile"
    assert by["Tom"]["mastery"]["C5"] == "fragile"
    assert by["Sami"]["mastery"]["C6"] == "fragile"
    assert {x["code"] for x in d["class_misconceptions"]} == {"M01", "M02", "M05"}
    assert any(a["competency"] == "C1" for a in d["alerts"])
    first = {(x["student"], x["action"], x["intervention"] or x["activity"]) for x in d["decisions"]}
    assert ("Inès", "intervention", "I01") in first
    assert ("Tom", "discriminating_activity", "E12") in first
    assert ("Sami", "discriminating_activity", "V04") in first


def test_roles_are_enforced(client, db):
    from sqlalchemy import select

    from app import models as m

    ines = login(client, "ines")
    assert client.get("/api/courses/CRS-MATH-3A/dashboard", headers=ines).status_code == 403
    assert client.get("/api/packs/maths-equations-inequations-1/referential", headers=ines).status_code == 403
    tom_id = db.scalar(select(m.User.id).where(m.User.username == "tom"))
    assert client.get(f"/api/students/{tom_id}", headers=ines).status_code == 403
    assert client.get("/api/students/me", headers=ines).status_code == 200
    assert client.post("/api/admin/reset-demo", headers=login(client, "martin")).status_code == 403


def test_student_profile_and_why(client, db):
    from sqlalchemy import select

    from app import models as m

    h = login(client, "martin")
    ines_id = db.scalar(select(m.User.id).where(m.User.username == "ines"))
    p = client.get(f"/api/students/{ines_id}", headers=h).json()
    assert p["mastery"]["C2"]["state"] == "mastered"
    le01 = next(e for e in p["events"] if e["code"] == "LE-A-01")
    assert le01["analysis"]["rupture_line"] == 1 and le01["analysis"]["misconception"] == "M01"
    m01 = next(d for d in p["diagnostics"] if d["misconception"] == "M01")
    assert [t["to"] for t in m01["transitions"]] == ["open", "confirmed", "resolving", "resolved"]
    s2 = client.get(f"/api/students/{ines_id}?session=S2", headers=h).json()
    assert s2["mastery"]["C2"]["state"] == "in_progress"  # pas de maîtrise le jour de la remédiation
    why = client.get(f"/api/students/{ines_id}/competencies/C2/evidence", headers=h).json()
    assert why["state"] == "mastered" and why["evidence"][0]["kind"] == "misconception_detected"


def test_submit_attempt_updates_profile(client):
    """Tom enregistre une nouvelle réponse : la borne est mal représentée (M05), une hypothèse s'ouvre
    et le tuteur propose aussitôt une question discriminante."""
    h = login(client, "tom")
    r = client.post("/api/students/me/attempts", headers=h, json={
        "activity": "E13", "steps": ["3x > 9", "x > 3"],
        "number_line": {"bound": "3", "closed": True, "side": "right"}})
    assert r.status_code == 201, r.text
    p = r.json()
    last = p["events"][-1]
    assert last["activity"]["code"] == "E13" and not last["analysis"]["correct"]
    # vue élève : ni code d'erreur type, ni solution attendue, ni solutions ligne par ligne
    assert last["analysis"]["misconception"] is None and "expected_solution" not in last["analysis"]
    assert "line_solutions" not in last["analysis"]
    # l'élève ne voit pas les hypothèses brutes ni les décisions du tuteur (cahier des charges §2) ;
    # l'enseignante, si.
    assert p["diagnostics"] == [] and p["recommendations"] == []
    tom_id = client.get("/api/auth/me", headers=h).json()["id"]
    p = client.get(f"/api/students/{tom_id}", headers=login(client, "martin")).json()
    seen = p["events"][-1]["analysis"]
    assert seen["misconception"] == "M05" and seen["detector"] == "notation"
    m05 = next(d for d in p["diagnostics"] if d["misconception"] == "M05")
    assert m05["status"] == "open" and m05["confidence"] == "medium"
    assert p["mastery"]["C6"]["state"] == "fragile"
    reco = next(x for x in p["recommendations"] if x["misconception"] == "M05")
    assert reco["action"] == "discriminating_activity" and reco["status"] == "proposed"


def test_preview_analysis(client):
    # l'analyse complète (solution attendue, erreur type) est réservée à l'enseignant
    assert client.post("/api/analysis/preview", headers=login(client, "tom"),
                       json={"activity": "E10", "steps": ["-2x < 6"]}).status_code == 403
    h = login(client, "martin")
    r = client.post("/api/analysis/preview", headers=h,
                    json={"activity": "E10", "steps": ["-2x < 6", "x < -3"]}).json()
    assert r["analysis"]["misconception"] == "M02"
    assert r["misconception"]["interventions"][0]["code"] == "I02"


def test_referential(client):
    d = client.get("/api/packs/maths-equations-inequations-1/referential", headers=login(client, "martin")).json()
    c5 = next(c for c in d["competencies"] if c["code"] == "C5")
    assert set(c5["requires"]) == {"C2", "C4"} and "M02" in c5["misconceptions"]
    assert c5["validation_status"] == "proposed"
    c1 = next(c for c in d["competencies"] if c["code"] == "C1")
    assert c1["coverage"]["discriminating"] == 0


def test_offline_llm_explanation_is_logged(client, db):
    from sqlalchemy import select

    from app import models as m

    h = login(client, "martin")
    ines_id = db.scalar(select(m.User.id).where(m.User.username == "ines"))
    p = client.get(f"/api/students/{ines_id}", headers=h).json()
    reco = next(r for r in p["recommendations"] if r["intervention"] == "I01")
    e = client.get(f"/api/students/{ines_id}/recommendations/{reco['id']}/explanation", headers=h).json()
    assert "balance" in e["text"] and e["provenance"]["replayed"]
    assert e["provenance"]["prompt"] == "explain_intervention_for_student@v1"
