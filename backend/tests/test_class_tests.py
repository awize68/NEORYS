"""Contrôles préparés avec NEORYS, passés dans Moodle, analysés compétence par compétence (docs/29)."""
from __future__ import annotations

import uuid
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import models as m
from app.services import class_tests as ct
from app.services import demo_moodle

COURSE = "CRS-MATH-3A"


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    demo_moodle.QUIZZES.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")
        db.commit()
    yield TestClient(app)
    demo_moodle.QUIZZES.clear()
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --------------------------------------------------------------------------- questions sans le réseau
def test_choices_are_the_answers_that_known_errors_produce(pack):
    from app.domain_engines import engine_for

    eng = engine_for(pack)
    q = ct.build_question(pack, eng, pack.activities["E01"])  # 3x + 5 = 20
    assert q["statement"] == "Résoudre l'équation 3x + 5 = 20." and q["answer"] == "x = 5"
    assert q["choices"][0] == {"text": "x = 5", "correct": True, "misconception": None}
    by_error = {c["misconception"]: c["text"] for c in q["choices"][1:]}
    assert by_error.get("M01") not in (None, "x = 5")  # réponse que donne « faire passer » sans changer le signe
    assert len({c["text"] for c in q["choices"]}) == len(q["choices"]) <= ct.MAX_CHOICES
    # Le prof réécrit l'équation : SymPy recalcule la bonne réponse et les choix
    q2 = ct.build_question(pack, eng, pack.activities["E01"], "2x + 4 = 10")
    assert q2["answer"] == "x = 3" and q2["statement"] == "Résoudre l'équation 2x + 4 = 10."
    with pytest.raises(ct.ClassTestError):
        ct.build_question(pack, eng, pack.activities["E01"], "2x + = 10")


def test_review_html_of_moodle_is_read_with_comma_marks():
    html = demo_moodle.question_html(1, "Résoudre l'équation 3x + 5 = 20.", "Réf. NEORYS AB2CD-Q1 · C2",
                                     ["x = 25/3", "x = 5", "x = 12"], checked=0)
    got = ct.parse_review({"questions": [{"slot": 1, "html": html, "mark": "0,00", "maxmark": 2.0},
                                         {"slot": 2, "html": "<p>Question sans repère</p>", "mark": "1,00",
                                          "maxmark": 1.0}]})
    assert got == [{"ref": "AB2CD", "question": "Q1", "fraction": 0.0, "choice": "x = 25/3", "slot": 1}]
    assert ct.chosen_answer(demo_moodle.question_html(1, "s", "r", ["a", "b"], checked=None)) is None


# --------------------------------------------------------------------------- parcours complet
def test_teacher_prepares_edits_validates_and_exports_for_moodle(client):
    h = login(client, "martin")
    info = client.get(f"/api/class-tests/courses/{COURSE}", headers=h).json()
    assert info["available"] and info["moodle"]["linked"]
    assert {c["code"] for c in info["competencies"]} >= {"C2", "C5"}
    assert client.get(f"/api/class-tests/courses/{COURSE}", headers=login(client, "ines")).status_code == 403

    t = client.post(f"/api/class-tests/courses/{COURSE}", headers=h, json={"competencies": ["C2", "C5"]}).json()
    ids = [q["id"] for q in t["questions"]]
    assert t["status"] == "draft" and ids == [f"Q{i + 1}" for i in range(len(ids))]
    assert {q["competency"] for q in t["questions"]} == {"C2", "C5"}
    assert all("sur C" in q["reason"] for q in t["questions"])  # proposition argumentée
    assert client.get(f"/api/class-tests/{t['id']}/moodle.xml", headers=h).status_code == 409  # pas encore validé

    # Modification : on remplace la dernière question, on change des points, on réécrit une équation.
    alt = client.get(f"/api/class-tests/{t['id']}/alternatives?competency=C5", headers=h).json()
    assert alt and all(a["activity"] not in {q["activity"] for q in t["questions"]} for a in alt)
    qs = [{"activity": q["activity"], "competency": q["competency"], "points": q["points"]} for q in t["questions"]]
    qs[-1] = {"activity": alt[0]["activity"], "competency": "C5", "points": 3}
    first = next(q for q in t["questions"] if q["activity"] == "E01") if any(
        q["activity"] == "E01" for q in t["questions"]) else None
    if first:
        qs[[q["activity"] for q in qs].index("E01")]["relation"] = "2x + 4 = 10"
    r = client.put(f"/api/class-tests/{t['id']}", headers=h, json={"title": "Contrôle n°3", "questions": qs})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["title"] == "Contrôle n°3" and t["questions"][-1]["points"] == 3
    bad = client.put(f"/api/class-tests/{t['id']}", headers=h,
                     json={"questions": [{"activity": "E01", "competency": "C5", "points": 2}]})
    assert bad.status_code == 422  # E01 n'évalue pas C5

    t = client.post(f"/api/class-tests/{t['id']}/validate", headers=h).json()
    assert t["status"] == "validated"
    assert client.put(f"/api/class-tests/{t['id']}", headers=h, json={"questions": qs}).status_code == 409

    r = client.get(f"/api/class-tests/{t['id']}/moodle.xml", headers=h)
    assert r.status_code == 200 and f"neorys-{t['ref']}.xml" in r.headers["content-disposition"]
    root = ET.fromstring(r.content)
    questions = root.findall("question[@type='multichoice']")
    assert len(questions) == len(t["questions"])
    q1 = questions[0]
    assert q1.findtext("idnumber") == f"NEORYS-{t['ref']}-Q1"
    assert f"Réf. NEORYS {t['ref']}-Q1" in q1.findtext("questiontext/text")
    tags = {x.findtext("text") for x in q1.findall("tags/tag")}
    assert tags == {"neorys", f"neorys-{t['questions'][0]['competency']}"}
    assert sum(1 for a in q1.findall("answer") if a.get("fraction") == "100") == 1


def test_results_read_from_moodle_update_competencies(client, seeded_db):
    from app.db import session_factory

    h = login(client, "martin")
    t = client.post(f"/api/class-tests/courses/{COURSE}", headers=h, json={"competencies": ["C2"]}).json()
    t = client.post(f"/api/class-tests/{t['id']}/validate", headers=h).json()
    with session_factory(seeded_db)() as db:
        test = db.get(m.ClassTest, uuid.UUID(t["id"]))
        trap = {q["id"]: next(i for i, c in enumerate(q["choices"]) if c["misconception"] == "M01")
                for q in test.questions if any(c["misconception"] == "M01" for c in q["choices"])}
        assert trap, "au moins une question de C2 a un choix qui trahit M01"
        answers = {"ines": {q["id"]: trap.get(q["id"], 1) for q in test.questions},
                   "sami": {q["id"]: 0 for q in test.questions}}
        demo_moodle.QUIZZES.clear()
        demo_moodle.pass_test(test, answers, quiz_id=7101, timeclose=2_000_000_000)  # test pas encore fermé
        ines = db.scalar(select(m.User).where(m.User.username == "ines"))
        before = db.scalar(select(func.count()).select_from(m.LearningEvent)
                           .where(m.LearningEvent.student_id == ines.id))

    r = client.post(f"/api/class-tests/{t['id']}/read", headers=h).json()
    assert r["report"]["quizzes"] == 0 and r["students"] == 0  # on attend la date de fin

    demo_moodle.QUIZZES[7101]["timeclose"] = 0
    r = client.post(f"/api/class-tests/{t['id']}/read", headers=h).json()
    n = len(t["questions"])
    assert r["report"]["results"] == 2 * n and r["report"]["traces"] == 2 * n
    assert r["test"]["moodle_quiz"] == t["title"] and r["students"] == 2
    c2 = next(c for c in r["competencies"] if c["code"] == "C2")
    assert c2["students"] == 2 and c2["succeeded"] == 1 and c2["struggling"] == ["Inès (élève A)"]
    assert r["misconceptions"][0]["code"] == "M01" and r["misconceptions"][0]["students"] == ["Inès (élève A)"]

    again = client.post(f"/api/class-tests/{t['id']}/read", headers=h).json()
    assert again["report"]["results"] == 0  # une tentative déjà lue ne crée rien

    with session_factory(seeded_db)() as db:
        ines = db.scalar(select(m.User).where(m.User.username == "ines"))
        evs = list(db.scalars(select(m.LearningEvent)
                              .join(m.ClassTestResult, m.ClassTestResult.event_id == m.LearningEvent.id)
                              .where(m.ClassTestResult.student_id == ines.id)))
        assert len(evs) == n
        assert db.scalar(select(func.count()).select_from(m.LearningEvent)
                         .where(m.LearningEvent.student_id == ines.id)) == before + n
        assert all(e.input_mode == "final" and e.client_meta["source"] == "moodle_quiz" for e in evs)
        kinds = set(db.scalars(select(m.Evidence.kind).where(m.Evidence.event_id.in_([e.id for e in evs]))))
        assert "misconception_detected" in kinds  # le mauvais choix est lu comme l'erreur type M01
        assert db.scalar(select(func.count()).select_from(m.XapiStatement)
                         .where(m.XapiStatement.source_id.in_([e.id for e in evs]))) == n
        # Rien de l'élève n'est gardé hors du choix proposé par NEORYS
        res = db.scalars(select(m.ClassTestResult).where(m.ClassTestResult.student_id == ines.id)).all()
        assert all(x.choice in {c["text"] for q in t["questions"] for c in q["choices"]} for x in res)


def test_partial_marks_are_kept_but_not_counted(db, pack):
    q = {"id": "Q1", "activity": "E01", "answer": "x = 5", "choices": [
        {"text": "x = 5", "correct": True, "misconception": None},
        {"text": "x = 12", "correct": False, "misconception": None}]}
    res = m.ClassTestResult(student_id=None, attempt="1", question="Q1", competency="C2", fraction=0.6)
    crs = db.scalar(select(m.Course).where(m.Course.code == COURSE))
    sess = db.scalars(select(m.LearningSession).where(m.LearningSession.course_id == crs.id)).first()
    assert ct._trace(db, res, q, None, crs, sess, {"E01": None}, None) is None
