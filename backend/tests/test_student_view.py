"""Espace élève : progression par chapitre et résumé de cours (fiche méthode vérifiée par SymPy)."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.domain_engines import get_engine
from app.packs.yaml_source import validate_pack
from app.services.student_view import publishable

CODE = re.compile(r"\b[CMIKPEVR]\d{1,2}\b")


@pytest.fixture
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from tests.conftest import DATA_DIR

    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db, DATA_DIR)


def login(client, username) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --------------------------------------------------------------------------- pack
def test_summary_examples_are_checked_by_the_engine(pack):
    engine = get_engine(pack.manifest.domain_engine.id)
    methods = [mt for mt in pack.methods.values() if mt.kind == "method"]
    assert len(methods) >= 4 and all(mt.examples for mt in methods)
    for mt in methods:
        for k, ex in enumerate(mt.examples):
            act = ex.as_activity(mt.example_code(k), mt.competencies)
            assert engine.check_activity(act) == [], mt.example_code(k)
            assert engine.solution_check(act) is not None


def test_a_wrong_example_is_refused(pack):
    broken = pack.model_copy(deep=True)
    ex = broken.methods["MT1"].examples[0]
    ex.worked_solution = [*ex.worked_solution[:-1], "x = 6"]
    ex.expected = {"solution": "6"}
    errors = validate_pack(broken).errors
    assert any("MT1-EX1" in e for e in errors)


def test_competencies_have_a_student_wording(pack):
    for c in pack.competencies.values():
        assert c.student_label and c.student_label.startswith("Je sais")


def test_publishable_rule():
    class Row:
        def __init__(self, status, prov):
            self.validation_status, self.provenance_type = status, prov

    assert publishable(Row("proposed", "teacher"))
    assert publishable(Row("validated", "ai"))
    assert not publishable(Row("proposed", "ai"))
    assert not publishable(Row("rejected", "teacher"))
    assert not publishable(Row("to_review", "document"))


# --------------------------------------------------------------------------- API
def test_progress_by_chapter_for_ines(client):
    h = login(client, "ines")
    r = client.get("/api/students/me/progress", headers=h)
    assert r.status_code == 200, r.text
    chapters = r.json()["chapters"]
    assert len(chapters) == 1
    ch = chapters[0]
    assert ch["chapter"]["code"] == "maths-equations-inequations-1"
    assert [s["code"] for s in ch["sessions"]] == ["S1", "S2", "S3", "S4"]
    comps = {c["code"]: c for c in ch["competencies"]}
    assert len(comps) == 6
    # après la séance 1, C2 était fragile (expected_states.yaml) : l'historique commence par là
    assert comps["C2"]["history"][0] == {"session": "S1", "state": "fragile", "label": "À consolider"}
    for c in comps.values():
        assert c["label"].startswith("Je sais")
        assert not CODE.search(c["message"]) and not CODE.search(c["label"])
    assert ch["headline"]


def test_progress_access_rules(client):
    tom = login(client, "tom")
    ines_id = client.get("/api/auth/me", headers=login(client, "ines")).json()["id"]
    assert client.get(f"/api/students/{ines_id}/progress", headers=tom).status_code == 403
    assert client.get(f"/api/students/{ines_id}/progress", headers=login(client, "martin")).status_code == 200


def test_summary_for_ines(client):
    h = login(client, "ines")
    r = client.get("/api/students/me/chapters/maths-equations-inequations-1/summary", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [e["code"] for e in d["essentials"]] == ["ES1", "ES2", "ES3"]
    assert [m["code"] for m in d["methods"]] == ["MT1", "MT2", "MT3", "MT4"]
    mt1 = d["methods"][0]
    assert mt1["steps"] and mt1["examples"]
    ex = mt1["examples"][0]
    assert ex["solution"] == "5" and ex["check"]["left_value"] == ex["check"]["right_value"] == "20"
    assert ex["verified_by"].startswith("algebra.linear_1var")
    # l'erreur type M01 d'Inès est résolue après la séance 4 : l'astuce est marquée « surmontée »
    assert mt1["tips"][0]["overcome"] and "opération inverse" in mt1["tips"][0]["text"]
    assert d["focus"] == []
    for m in d["methods"]:
        for t in m["tips"]:
            assert not CODE.search(t["text"].replace("x", ""))


def test_summary_highlights_active_difficulties(client):
    h = login(client, "ines")
    d = client.get("/api/students/me/chapters/maths-equations-inequations-1/summary?session=S1", headers=h).json()
    mt1 = d["methods"][0]
    # après la séance 1, M01 est confirmée chez Inès : l'astuce correspondante passe en tête
    assert mt1["tips"][0]["for_you"] and "opération inverse" in mt1["tips"][0]["text"]
    assert mt1["for_you"]
    assert any("opération inverse" in t["text"] for t in d["focus"])


def test_summary_hides_sections_to_review(client, seeded_db):
    from sqlalchemy import select

    from app import models as m
    from app.db import session_factory

    with session_factory(seeded_db)() as db:
        row = db.scalar(select(m.Method).where(m.Method.code == "MT2"))
        row.validation_status = "to_review"
        db.commit()
    d = client.get("/api/students/me/chapters/maths-equations-inequations-1/summary",
                   headers=login(client, "ines")).json()
    assert "MT2" not in [m["code"] for m in d["methods"]]
