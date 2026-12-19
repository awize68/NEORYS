"""« Préparer le Brevet / le Bac » (lot S10) : bibliothèque d'annales par pays, relecture, travail de l'élève."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.country_packs.loader import get_pack
from app.services import exams as xs


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services import demo_exams
    from app.services.seed import reset_demo

    with session_factory(seeded_db)() as db:
        demo_exams.add(db)
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_country_pack_declares_exams_and_official_sources():
    pack = get_pack("fr")
    assert {e.code: e.level for e in pack.exams.exams} == {"brevet": "3e", "bac": "Tle", "bac-anticipe": "1re"}
    src = next(s for s in pack.exams.sources if s.code == "eduscol-dnb")
    assert xs.check_url(src, "https://eduscol.education.gouv.fr/sujet.pdf")
    for bad in ("https://www.annabac.com/sujet.pdf", "http://eduscol.education.gouv.fr/x.pdf",
                "https://eduscol.education.gouv.fr.evil.com/x.pdf"):
        with pytest.raises(xs.ExamError):
            xs.check_url(src, bad)


def test_final_answers_are_compared_by_sympy_not_by_the_llm():
    assert xs.same_answer("19/12", "19/12") and xs.same_answer("1,5833333", "19/12")
    assert xs.same_answer("x = 4", "4") and xs.same_answer("10 cm", "10")
    assert xs.same_answer("(2x+3)(x-1)", "2x^2 + x - 3") and not xs.same_answer("2x^2-3", "2x^2 + x - 3")
    assert xs.same_answer("je ne sais pas ???", "4") is None


def test_menu_entry_only_for_exam_levels_and_library_shared_by_level(client):
    noah, lea, ines = login(client, "noah"), login(client, "lea"), login(client, "ines")
    assert [e["code"] for e in client.get("/api/exams/me", headers=noah).json()["exams"]] == ["brevet"]
    assert client.get("/api/exams/me", headers=lea).json()["exams"] == []  # 6e : pas d'examen
    lib = client.get("/api/exams/library", headers=noah).json()
    # Inès est en 3e dans une autre classe, avec un autre professeur : même bibliothèque
    assert client.get("/api/exams/library", headers=ines).json()["papers"] == lib["papers"]
    assert [p["title"] for p in lib["papers"]] == \
        ["Diplôme national du brevet 2026 — Mathématiques (Sujet d'entraînement A)"]  # B attend la relecture
    assert client.get("/api/exams/library", headers=lea).json()["papers"] == []


def test_practice_answers_help_ladder_and_typical_mistakes(client):
    noah = login(client, "noah")
    paper = client.get("/api/exams/library", headers=noah).json()["papers"][0]
    a = client.post(f"/api/exams/library/{paper['id']}/attempts", json={"mode": "practice"}, headers=noah).json()
    q = next(x for x in a["questions"] if x["number"] == "2.1")
    assert "correction" not in q and "expected" not in q
    base = f"/api/exams/attempts/{a['attempt']['id']}/questions/{q['id']}"
    r = client.post(f"{base}/answer", json={"answer": "14"}, headers=noah).json()
    assert r["result"] == "incorrect" and "carrés" in r["feedback"]
    rungs = [client.post(f"{base}/help", headers=noah).json() for _ in range(q["help_total"])]
    assert [x["rung"]["kind"] for x in rungs] == ["method", "hint", "hint", "solution"]
    assert rungs[-1]["rung"]["expected"] == "10" and rungs[-1]["done"]
    assert client.post(f"{base}/answer", json={"answer": "10 cm"}, headers=noah).json()["result"] == "correct"
    again = client.post(f"/api/exams/library/{paper['id']}/attempts", json={"mode": "practice"}, headers=noah).json()
    assert again["attempt"]["id"] == a["attempt"]["id"]  # l'entraînement reprend là où il en était


def test_mock_exam_is_silent_until_submitted_then_scored(client):
    noah = login(client, "noah")
    paper = client.get("/api/exams/library", headers=noah).json()["papers"][0]
    a = client.post(f"/api/exams/library/{paper['id']}/attempts", json={"mode": "mock"}, headers=noah).json()
    assert a["attempt"]["deadline"] and a["attempt"]["mode"] == "mock"
    by = {q["number"]: q for q in a["questions"]}
    att = f"/api/exams/attempts/{a['attempt']['id']}"
    assert client.post(f"{att}/questions/{by['1.1']['id']}/answer", json={"answer": "19/12"},
                       headers=noah).json() == {"saved": True}
    client.post(f"{att}/questions/{by['3.2']['id']}/answer", json={"answer": "25"}, headers=noah)
    assert client.post(f"{att}/questions/{by['1.1']['id']}/help", headers=noah).status_code == 409
    done = client.post(f"{att}/submit", headers=noah).json()
    assert done["attempt"]["submitted"] and done["attempt"]["score"] == 6
    out = {q["number"]: q for q in done["questions"]}
    assert out["3.2"]["work"]["result"] == "incorrect" and out["3.2"]["correction"]["expected"] == "5"
    r = client.post(f"{att}/questions/{by['2.3']['id']}/self", json={"points": 99}, headers=noah).json()
    assert r["attempt"]["score"] == 16 and r["attempt"]["score_on_scale"] == 3.2  # 10 points au plus, ramenés /20
    assert client.post(f"{att}/questions/{by['1.1']['id']}/answer", json={"answer": "1"},
                       headers=noah).status_code == 409


def test_manager_reviews_then_publishes_with_licence(client):
    t = login(client, "admin")
    papers = client.get("/api/exams/papers", headers=t).json()
    b = next(p for p in papers if p["status"] == "review")
    assert b["licence_checked"]  # source NEORYS : réutilisation permise d'office
    full = client.get(f"/api/exams/papers/{b['id']}", headers=t).json()
    assert len(full["questions"]) == 6 and not any(q["validated"] for q in full["questions"])
    r = client.patch(f"/api/exams/papers/{b['id']}", json={"action": "publish"}, headers=t)
    assert r.status_code == 409 and "valider" in r.json()["detail"]
    q0 = full["questions"][0]
    bad = client.patch(f"/api/exams/papers/{b['id']}/questions/{q0['id']}",
                       json={"answer_kind": "value", "expected": "???"}, headers=t)
    assert bad.status_code == 422
    for q in full["questions"]:
        r = client.patch(f"/api/exams/papers/{b['id']}/questions/{q['id']}", json={"validate": True}, headers=t)
        assert r.status_code == 200 and r.json()["validated"], r.text
    r = client.patch(f"/api/exams/papers/{b['id']}", json={"licence_checked": False, "action": "publish"}, headers=t)
    assert r.status_code == 409 and "licence" in r.json()["detail"]
    r = client.patch(f"/api/exams/papers/{b['id']}", json={"licence_checked": True, "action": "publish"}, headers=t)
    assert r.status_code == 200 and r.json()["status"] == "published"
    noah = login(client, "noah")
    assert len(client.get("/api/exams/library", headers=noah).json()["papers"]) == 2
    # RAG local : la même méthode dans l'autre annale
    lib = client.get("/api/exams/library", headers=noah).json()["papers"]
    a_id = next(p["id"] for p in lib if "A)" in p["title"])
    a = client.post(f"/api/exams/library/{a_id}/attempts", json={"mode": "practice"}, headers=noah).json()
    q = next(x for x in a["questions"] if x["number"] == "2.1")
    sim = client.get(f"/api/exams/library/{a_id}/similar", params={"question": q["id"]}, headers=noah).json()
    assert sim and sim[0]["statement"] == "Calculer la longueur EF."


def test_import_rules_and_students_cannot_manage(client):
    t, noah = login(client, "admin"), login(client, "noah")
    assert client.get("/api/exams/papers", headers=noah).status_code == 403
    assert client.get("/api/exams/papers", headers=login(client, "martin")).status_code == 403  # réservé au Responsable
    cat = client.get("/api/exams/catalog", headers=t).json()
    assert {e["code"] for e in cat["exams"]} == {"brevet", "bac", "bac-anticipe"}
    files = {"file": ("sujet.md", b"# Sujet\n\n1. Calculer 2 + 2.", "text/markdown")}
    form = {"exam": "bac", "subject": "mathematiques", "year": "2026", "source": "eduscol-dnb"}
    r = client.post("/api/exams/papers", data=form, files=files, headers=t)
    assert r.status_code == 422  # la source Éduscol DNB ne publie pas de sujets de Bac
    form["source"] = "education-gouv-bac"
    form["source_url"] = "https://www.annabac.com/x.pdf"
    assert client.post("/api/exams/papers", data=form, files=files, headers=t).status_code == 422
    form["source_url"] = "https://www.education.gouv.fr/sujet.pdf"
    r = client.post("/api/exams/papers", data=form, files=files, headers=t)
    assert r.status_code == 201 and not r.json()["licence_checked"]  # licence à vérifier avant publication
    assert client.post("/api/exams/papers", data=form, files=files, headers=t).status_code == 409  # doublon
    pid = r.json()["id"]
    r = client.post(f"/api/exams/papers/{pid}/prepare", headers=t)  # hors ligne, sans enregistrement : échec propre
    assert r.status_code == 202
    assert client.get(f"/api/exams/papers/{pid}", headers=t).json()["status"] == "failed"
    assert client.delete(f"/api/exams/papers/{pid}", headers=t).status_code == 204


def test_legal_profile_can_forbid_a_remote_llm():
    pack = get_pack("fr").model_copy(deep=True)
    pack.legal.foreign_ai_api = False

    class Remote:
        name = "anthropic"

    class Local:
        name = "ollama"

    with pytest.raises(xs.ExamError):
        xs.check_ai_allowed(pack, Remote())
    xs.check_ai_allowed(pack, Local())


def test_offline_bundle_checks_numbers_by_hash_and_sync_is_idempotent(client):
    import uuid

    from app.domain_engines.algebra_linear.engine import light_hash

    noah = login(client, "noah")
    b = client.get("/api/exams/offline", headers=noah).json()
    paper = next(p for p in b["papers"] if "A)" in p["title"])
    by = {q["number"]: q for q in paper["questions"]}
    chk = by["2.1"]["check"]
    assert chk["hash"] == light_hash(chk["salt"], "eq:10/1")
    assert "eq:10" not in str(chk)  # la réponse n'est pas en clair (le haché, aléatoire, peut contenir « 10 »)
    assert by["1.2"]["check"] is None  # expression : vérifiée au retour du réseau
    assert by["2.1"]["figure"]["given"] and by["2.1"]["figure"]["steps"] == []  # figure du sujet
    att = {"id": str(uuid.uuid4()), "paper": paper["id"], "mode": "mock", "submitted_at": "2026-12-17T10:00:00Z",
           "answers": {by["1.2"]["id"]: {"answer": "2x^2 + x - 3"}, by["2.1"]["id"]: {"answer": "14", "help": 0},
                       by["2.3"]["id"]: {"answer": "réciproque de Thalès", "self_points": 8}}}
    r = client.post("/api/exams/offline/sync", json={"attempts": [att]}, headers=noah).json()["attempts"][0]
    assert r["status"] == "created" and r["score"] == 7 + 8  # 1.2 juste (revérifiée), 2.1 fausse, 2.3 auto-évaluée
    assert r["results"][by["2.1"]["id"]]["result"] == "incorrect"
    again = client.post("/api/exams/offline/sync", json={"attempts": [att]}, headers=noah).json()["attempts"][0]
    assert again["status"] == "updated" and again["score"] == 15  # renvoi : pas de doublon
    lea = login(client, "lea")
    assert client.post("/api/exams/offline/sync", json={"attempts": [att]},
                       headers=lea).json()["attempts"][0]["status"] == "rejected"  # 6e : pas d'annales


def test_teacher_sees_mock_exam_results_of_the_class(client, seeded_db):
    from sqlalchemy import select

    from app import models as m
    from app.db import session_factory

    t = login(client, "martin")
    with session_factory(seeded_db)() as db:  # cours de 3e de martin (classe d'Inès)
        code = db.scalar(select(m.Course.code).join(m.Group, m.Group.id == m.Course.group_id)
                         .where(m.Group.level == "3e", m.Course.discipline == "mathematiques"))
    ines = login(client, "ines")
    paper = client.get("/api/exams/library", headers=ines).json()["papers"][0]
    a = client.post(f"/api/exams/library/{paper['id']}/attempts", json={"mode": "mock"}, headers=ines).json()
    q11 = next(q for q in a["questions"] if q["number"] == "1.1")
    client.post(f"/api/exams/attempts/{a['attempt']['id']}/questions/{q11['id']}/answer", json={"answer": "8/10"},
                headers=ines)
    client.post(f"/api/exams/attempts/{a['attempt']['id']}/submit", headers=ines)
    with session_factory(seeded_db)() as db:  # copie rendue : une trace xAPI pseudonymisée (docs/28)
        st = db.scalar(select(m.XapiStatement.statement).where(
            m.XapiStatement.source_id == uuid.UUID(a["attempt"]["id"])))
        assert st["verb"]["id"].endswith("/completed") and st["result"]["score"]["raw"] == 0
        assert "8/10" not in str(st) and "Inès" not in str(st)
    r = client.get(f"/api/exams/classes/{code}/results", headers=t).json()
    assert r["exams"][0]["code"] == "brevet"
    row = next(s for s in r["students"] if s["name"].startswith("Inès"))
    assert row["mocks"] and row["mocks"][0]["score"] == 0
    weakest = r["papers"][0]["weakest"]
    assert weakest and weakest[0]["success"] == 0.0
    assert client.get(f"/api/exams/classes/{code}/results", headers=login(client, "durand")).status_code == 403


def test_responsable_adds_a_checked_figure():
    from app.services.demo_exams import TRIANGLE

    assert xs.check_figure(TRIANGLE) is TRIANGLE
    with pytest.raises(xs.ExamError):
        xs.check_figure({"given": [{"id": "s", "kind": "segment", "through": ["X", "Y"]}]})
