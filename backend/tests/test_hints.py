"""Échelle d'indices progressifs du tuteur : contenu du pack, choix des indices, effet sur la maîtrise, API."""
from __future__ import annotations

import uuid

import pytest

from app.core.evidence import evidences_for
from app.core.hints import line_check, next_hint, rephrasing_is_safe
from app.core.timeline import StudentTimeline, TraceInput
from app.domain_engines import Response, get_engine
from app.domain_engines.algebra_linear.engine import mutations, parse_rel, solset


@pytest.fixture(scope="module")
def engine(pack):
    return get_engine(pack.manifest.domain_engine.id)


def climb(pack, engine, act_code, steps, n=5, **kw):
    prev, out = {}, []
    for _ in range(n):
        h = next_hint(pack, engine, pack.activities[act_code], Response(steps=steps, **kw), prev)
        out.append(h)
        if not h.counts:
            break
        prev[h.focus] = h.level
    return out


# --------------------------------------------------------------------------- contenu du pack
def test_every_misconception_and_competency_has_a_ladder(pack):
    targets = {h.misconception or h.competency for h in pack.hints.values()}
    assert set(pack.misconceptions) <= targets
    assert set(pack.competencies) <= targets
    for h in pack.hints.values():
        assert h.nudge and h.rule and h.example is not None
        assert h.method in pack.methods


def test_examples_are_checked_and_never_an_exercise_of_the_pack(pack, engine):
    exercises = list(pack.activities.values()) + list(pack.items.values())
    for h in pack.hints.values():
        ex = h.example.as_activity(h.example_code(), [])
        assert engine.check_activity(ex) == [], h.id
        assert not any(engine.same_problem(ex, a) for a in exercises), h.id


def test_same_problem_ignores_writing_but_not_the_numbers(pack, engine):
    from app.packs.schema import Activity

    def act(rel):
        return Activity(id="T", type="equation", statement="", math={"relation": rel}, competencies=[])

    assert engine.same_problem(act("3*x + 5 = 20"), act("5 + 3*x = 20"))
    assert engine.same_problem(act("3*x + 5 = 20"), act("20 = 3*x + 5"))
    assert not engine.same_problem(act("3*x + 5 = 20"), act("x/2 + 1 = 4"))  # même solution, autre exercice


# --------------------------------------------------------------------------- choix des indices
def test_ladder_for_a_recognised_misconception(pack, engine):
    hints = climb(pack, engine, "E01", ["3x + 5 = 20", "3x = 20 + 5"])
    assert [h.level for h in hints] == [1, 2, 3, 4, 4]
    assert {h.ladder for h in hints} == {"H-M01"}
    assert hints[0].text == pack.hints["H-M01"].nudge
    # niveau 2 : la ligne fausse et un contre-exemple calculé, pris parmi les solutions de la ligne FAUSSE
    assert hints[1].line == 1 and hints[1].details["counter_check"]["value"] == "25/3"
    assert hints[2].text == pack.hints["H-M01"].rule and hints[2].details["method"]["code"] == "MT1"
    assert hints[3].details["example"]["statement"] == "Résoudre 2x + 7 = 19."
    assert hints[4].exhausted and "professeur" in hints[4].text


def test_stuck_student_gets_the_next_move(pack, engine):
    hints = climb(pack, engine, "E04", ["5x - 3 = 2x + 9"], n=2)
    assert hints[0].situation == "stuck" and hints[0].ladder == "H-C2"
    assert hints[1].details["move"] == "gather_x"


def test_unrecognised_error_uses_the_competency_ladder(pack, engine):
    h = climb(pack, engine, "E01", ["3x + 5 = 20", "3x = 1"], n=1)[0]
    assert h.ladder == "H-C2" and h.text == pack.hints["H-C2"].nudge_error


def test_notation_and_context_ladders(pack, engine):
    nl = climb(pack, engine, "E13", ["3x > 9", "x > 3"], n=1,
               number_line={"bound": "3", "closed": True, "side": "right"})[0]
    assert nl.situation == "number_line" and nl.ladder == "H-M05"
    ctx = climb(pack, engine, "E14", ["3x <= 20", "x <= 20/3"], n=1, context_answer=7)[0]
    assert ctx.situation == "context" and ctx.ladder == "H-M07"


def test_no_hint_when_the_answer_is_complete(pack, engine):
    h = climb(pack, engine, "E01", ["3x + 5 = 20", "3x = 15", "x = 5"])[0]
    assert h.level == 0 and not h.counts


def test_a_rejected_ladder_is_never_used(pack, engine):
    p = pack.model_copy(deep=True)
    p.hints["H-M01"].validation_status = "rejected"
    h = climb(p, engine, "E01", ["3x + 5 = 20", "3x = 20 + 5"], n=1)[0]
    assert h.ladder != "H-M01"


def test_counter_check_never_reveals_a_solution(pack, engine):
    """Pour chaque exercice et chaque transformation fautive cataloguée, le contre-exemple de niveau 2 n'est
    jamais une solution de l'exercice."""
    names = {d.mutation for m in pack.misconceptions.values() for d in m.detectors if d.mutation}
    checked = 0
    for act in pack.activities.values():
        rel = act.math.get("relation")
        if act.type not in ("equation", "inequation", "problem") or not rel:
            continue
        target = solset(parse_rel(rel))
        for name in names:
            for cand in mutations(name, rel):
                lhs, op, rhs = cand
                line = f"{lhs} {op} {rhs}"
                cc = engine.counter_check(rel, line)
                if cc is None:
                    continue
                from sympy import sympify

                assert sympify(cc["value"]) not in target, (act.id, name, cc)
                checked += 1
    assert checked > 10


def test_line_check_never_gives_the_solution(pack, engine):
    act = pack.activities["E01"]
    out = line_check(engine, act, Response(steps=["3x + 5 = 20", "3x = 20 + 5", "3x = 25"]), pack)
    assert [x["status"] for x in out["lines"]] == ["ok", "wrong", "unchecked"]
    flat = str(out)
    assert "x = 5" not in flat and "M01" not in flat and "expected" not in flat


def test_rephrasing_guard():
    assert rephrasing_is_safe("Avec x = 25/3, ta ligne 2 est vraie.", "Si tu prends x = 25/3, la ligne 2 marche.")
    assert not rephrasing_is_safe("Relis ta ligne.", "Relis ta ligne : 3x = 15 donc x = 5.")


# --------------------------------------------------------------------------- effet sur la maîtrise
def test_a_success_with_hints_weighs_less(pack):
    act = pack.activities["E10"]
    res = get_engine(pack.manifest.domain_engine.id).analyze(act, Response(steps=["-2x < 6", "x > -3"]),
                                                             pack.misconceptions)
    free = evidences_for("e", "S1", act, res, pack.misconceptions, pack.policy, 0)
    nudged = evidences_for("e", "S1", act, res, pack.misconceptions, pack.policy, 1)
    ruled = evidences_for("e", "S1", act, res, pack.misconceptions, pack.policy, 3)
    assert free[0].weight == 3 and free[0].strong
    assert nudged[0].weight == 2.25 and nudged[0].strong  # une simple relance laisse la réussite forte
    assert ruled[0].weight == 1.5 and not ruled[0].strong and ruled[0].hint_level == 3


def test_an_assisted_success_does_not_reject_a_hypothesis(pack):
    def run(level):
        tl = StudentTimeline(pack)
        tl.process(TraceInput("t1", "S1", "E10", Response(steps=["-2x < 6", "x < -3"])))
        assert tl.diags["M02"].status == "open"
        tl.process(TraceInput("t2", "S1", "E12", Response(steps=["-x <= 5", "x >= -5"]), hint_level=level))
        return tl.diags["M02"].status

    assert run(0) == "rejected"
    assert run(1) == "rejected"
    assert run(3) == "open"


# --------------------------------------------------------------------------- API et traces
@pytest.fixture
def client(seeded_db):
    from fastapi.testclient import TestClient

    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from tests.conftest import DATA_DIR

    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db, DATA_DIR)


def login(client, username) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_hints_are_traces_seen_by_the_teacher(client):
    ines = login(client, "ines")
    attempt = str(uuid.uuid4())
    work = {"activity": "V05", "steps": ["6x = 18", "x = 18 - 6"], "attempt_id": attempt}
    levels = []
    for _ in range(3):
        r = client.post("/api/tutor/hints", json=work, headers=ines)
        assert r.status_code == 201, r.text
        levels.append(r.json()["level"])
    assert levels == [1, 2, 3]
    assert r.json()["ladder"] == "H-M03" and r.json()["attempt"] == {
        "count": 3, "max_level": 3, "factor": 0.5, "assisted": True}

    r = client.post("/api/students/me/attempts", headers=ines,
                    json={"activity": "V05", "steps": ["6x = 18", "x = 18/6", "x = 3"], "attempt_id": attempt})
    assert r.status_code == 201, r.text
    ev = next(e for e in r.json()["events"] if e["id"] == r.json()["created_event"])
    assert ev["hint_level"] == 3 and len(ev["hints"]) == 3
    assert all(x["hint_level"] == 3 for x in ev["evidence"])
    assert ev["evidence"][0]["weight"] == 1.5  # vérification réussie (3) × 0,5

    martin = login(client, "martin")
    sid = client.get("/api/auth/me", headers=ines).json()["id"]
    prof = client.get(f"/api/students/{sid}", headers=martin).json()
    assert prof["hints"]["total"] == 3
    assert prof["hints"]["by_focus"][0]["code"] == "M03"
    assert prof["hints"]["unsubmitted"] == []


def test_hint_rules_for_students_and_teachers(client):
    ines, martin = login(client, "ines"), login(client, "martin")
    work = {"activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"]}
    # l'enseignant essaie l'échelle sans rien enregistrer ; il ne peut pas « demander » un indice d'élève
    r = client.post("/api/tutor/hints/preview", json=work | {"previous": {"H-M01": 1}}, headers=martin)
    assert r.json()["level"] == 2
    assert client.post("/api/tutor/hints", json=work | {"attempt_id": str(uuid.uuid4())},
                       headers=martin).status_code == 403
    assert client.post("/api/tutor/hints/preview", json=work, headers=ines).status_code == 403
    # vérification ligne par ligne pour l'élève, sans la solution
    c = client.post("/api/tutor/check", json=work, headers=ines).json()
    assert [x["status"] for x in c["lines"]] == ["ok", "wrong"] and "x = 5" not in str(c)


def test_rephrasing_offline_keeps_the_pack_text(client):
    ines = login(client, "ines")
    r = client.post("/api/tutor/hints", headers=ines, json={
        "activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"], "attempt_id": str(uuid.uuid4())}).json()
    out = client.post(f"/api/tutor/hints/{r['id']}/rephrase", headers=ines).json()
    assert out["rephrased"] is False and out["text"] == r["text"]
