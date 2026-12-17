"""Fenêtre « Figure » : construction de référence, vérification de la figure de l'élève, erreurs types, indices."""

import uuid
from pathlib import Path

import pytest

from app.figures.check import analyze, check_spec, next_step, replay
from app.figures.geometry import Circle, Point, Straight, evaluate, intersections
from app.figures.schema import FigureSpec
from app.packs.yaml_source import read_and_validate

PACK = Path(__file__).resolve().parents[2] / "data" / "packs" / "maths-symetrie-axiale-6e"


@pytest.fixture(scope="module")
def geo():
    return read_and_validate(PACK)


def fig(*objects):
    return {"objects": list(objects), "log": []}


def pt(x, y):
    return {"kind": "point", "x": x, "y": y}


def test_intersections_are_exact():
    d = Straight(Point(0, 0), Point(1, 1))
    c = Circle(Point(0, 0), 2 ** 0.5)
    pts = sorted(intersections(d, c), key=lambda p: p.x)
    assert pts[0].x == pytest.approx(-1) and pts[1].y == pytest.approx(1)
    two = intersections(Circle(Point(0, 0), 5), Circle(Point(6, 0), 5))
    assert sorted(round(p.y, 6) for p in two) == [-4, 4]
    assert intersections(Straight(Point(0, 0), Point(1, 0)), Straight(Point(0, 1), Point(1, 1))) == []


def test_geometry_pack_is_valid_and_answers_are_right(geo):
    ref = evaluate(geo.activities["F03"].figure.construction, evaluate(geo.activities["F03"].figure.given))
    assert ref["Ap"].x == pytest.approx(6) and ref["Ap"].y == pytest.approx(2)  # A(2, 6), axe y = x


def test_student_figure_is_checked_and_typical_errors_recognised(geo):
    f01, f03, f04 = (geo.activities[k].figure for k in ("F01", "F03", "F04"))
    assert analyze(f01, fig(pt(8, 5)))["correct"]
    assert analyze(f01, fig(pt(8.02, 4.99)))["correct"]  # tolérance
    wrong = analyze(f01, fig(pt(9, 5)))  # sur la perpendiculaire, mauvaise distance
    assert not wrong["correct"] and wrong["misconception"] == "MG2"
    assert analyze(f03, fig(pt(10, 6)))["misconception"] == "MG1"  # reporté horizontalement
    assert analyze(f03, fig(pt(2, -2)))["misconception"] == "MG1"  # reporté verticalement
    assert analyze(f03, fig(pt(1, 1)))["misconception"] is None  # erreur non reconnue
    assert analyze(f01, fig())["empty"]
    # médiatrice : toute droite (ou segment) posée sur la médiatrice convient
    m = {"kind": "line", "p": [5 - 1, 4 + 3], "q": [5 + 1, 4 - 3]}  # milieu (5, 4), direction (-1, 3)
    assert analyze(f04, fig(m))["correct"]
    assert not analyze(f04, fig({"kind": "line", "p": [5, 0], "q": [5, 8]}))["correct"]


def test_next_step_and_replay_follow_the_reference_construction(geo):
    f01 = geo.activities["F01"].figure
    assert next_step(f01, fig())["id"] == "p"
    perp = {"kind": "line", "p": [0, 5], "q": [10, 5]}
    assert next_step(f01, fig(perp))["id"] == "H"
    r = replay(f01)
    assert [s["object"]["kind"] for s in r["steps"]] == ["line", "point", "circle", "point"]
    assert r["steps"][-1]["object"]["label"] == "A'" and all(s["say"] for s in r["steps"])


def test_badly_written_figures_are_refused():
    spec = FigureSpec.model_validate({
        "given": [{"id": "A", "kind": "point", "at": [1, 1]}, {"id": "d", "kind": "line", "through": [[0, 0], [0, 5]]}],
        "construction": [{"id": "Ap", "kind": "reflection", "of": "A", "axis": "d"}],
        "answer": ["Ap", "Z"],
        "mistakes": [{"misconception": "MX", "match": "W",
                      "construction": [{"id": "W", "kind": "reflection", "of": "A", "axis": "d"}]}],
        "tools": ["laser"]})
    errors = " | ".join(check_spec(spec, "T1"))
    assert "réponse Z absente" in errors and "donne la bonne réponse" in errors and "outil inconnu laser" in errors


def test_construction_exercise_end_to_end(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.test_hints import login

    client = TestClient(app)
    lea = login(client, "lea")
    acts = client.get("/api/analysis/activities", headers=lea).json()
    f01 = next(a for a in acts if a["code"] == "F01")
    assert f01["figure"]["given"][0] == {"id": "A", "label": "A", "kind": "point", "x": 2.0, "y": 5.0}
    assert "construction" not in f01["figure"] and "mistakes" not in f01["figure"]  # jamais la réponse
    c = client.post("/api/tutor/check", json={"activity": "F01", "figure": fig(pt(8, 5))}, headers=lea).json()
    assert c["solved"] and c["progress"]["ok"] == 1
    attempt = str(uuid.uuid4())
    levels = []
    for _ in range(4):
        h = client.post("/api/tutor/hints", json={"activity": "F03", "attempt_id": attempt,
                                                    "figure": fig(pt(10, 6))}, headers=lea).json()
        levels.append((h["level"], h["misconception"]))
    assert levels[0] == (1, "MG1") and levels[-1][0] == 4
    assert h["details"]["example"]["figure"]["steps"]  # construction semblable montrée pas à pas
    r = client.post("/api/students/me/attempts", json={"activity": "F03", "figure": fig(pt(6, 2)),
                                                         "attempt_id": attempt}, headers=lea)
    assert r.status_code == 201
    ev = next(e for e in r.json()["events"] if e["id"] == r.json()["created_event"])
    assert ev["analysis"]["correct"] and ev["input_mode"] == "figure"
    assert ev["hint_level"] == 4  # réussite aidée : elle pèse moins sur la maîtrise
