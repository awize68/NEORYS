"""Orchestrateur borné : routage des questions libres, plans fixés, traces, jamais la solution."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app import models as m
from app.agent.orchestrator import PLANS
from app.agent.router import Intent, route
from app.ai.embeddings import LexicalEmbedder


@pytest.mark.parametrize("message,intent", [
    ("pourquoi c'est faux ?", Intent.POURQUOI_FAUX),
    ("Donne-moi la réponse stp", Intent.DEMANDE_SOLUTION),
    ("tu peux le faire à ma place", Intent.DEMANDE_SOLUTION),
    ("c'est quoi le coefficient de x", Intent.DEFINITION),
    ("j'ai fini", Intent.EXERCICE_SUIVANT),
    ("est-ce que mon calcul est bon", Intent.VERIFIER),
    ("je suis bloqué", Intent.BLOQUE),
    ("raconte une blague", Intent.HORS_SUJET),
    ("", Intent.BLOQUE),
    ("hmm", Intent.BLOQUE),
])
def test_routing(message, intent):
    assert route(message, LexicalEmbedder()).intent == intent


def test_every_intent_has_a_fixed_plan():
    assert set(PLANS) == set(Intent)
    assert all(set(p) <= {"hint", "check", "define", "next"} for p in PLANS.values())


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


def test_asking_for_the_solution_gives_the_next_hint_and_a_trace(client, seeded_db):
    from app.db import session_factory

    ines = login(client, "ines")
    work = {"activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"], "attempt_id": str(uuid.uuid4())}
    r1 = client.post("/api/tutor/ask", headers=ines, json=work | {"message": "pourquoi c'est faux ?"})
    assert r1.status_code == 200, r1.text
    a = r1.json()
    assert a["intent"] == "pourquoi_faux" and a["hint"]["level"] == 1 and a["sources"]
    assert "trace" not in a
    b = client.post("/api/tutor/ask", headers=ines, json=work | {"message": "donne moi la réponse"}).json()
    assert b["intent"] == "demande_solution" and b["hint"]["level"] == 2
    assert b["text"].startswith("Je ne donne pas la solution") and "x = 5" not in b["text"]
    with session_factory(seeded_db)() as db:
        rows = list(db.scalars(select(m.HintRequest).where(m.HintRequest.attempt_id == uuid.UUID(
            work["attempt_id"]))))
        assert len(rows) == 2 and rows[1].details["agent"]["intent"] == "demande_solution"
        log = db.scalar(select(m.AuditLog).where(m.AuditLog.action == "tutor.ask").order_by(
            m.AuditLog.at.desc()).limit(1))
        assert log.details["intent"] and "message" not in log.details  # la question n'est pas conservée


def test_definition_next_check_and_off_topic(client):
    ines = login(client, "tom")  # Inès a fait tous les exercices faisables dans « M'exercer » pour C6
    base = {"activity": "E02", "steps": [], "attempt_id": str(uuid.uuid4())}
    d = client.post("/api/tutor/ask", headers=ines, json=base | {"message": "c'est quoi une inconnue ?"}).json()
    assert d["intent"] == "definition" and d["sources"][0]["anchor"] == "1-vocabulaire"
    n = client.post("/api/tutor/ask", headers=ines, json=base | {"message": "j'ai fini"}).json()
    assert n["next"]["activity"] and n["text"].startswith("Je te conseille")
    c = client.post("/api/tutor/ask", headers=ines, json=base | {
        "steps": ["x - 7 = 12", "x = 19"], "message": "j'ai bon ?"}).json()
    assert c["intent"] == "verifier" and c["text"]
    o = client.post("/api/tutor/ask", headers=ines, json=base | {"message": "raconte une blague"}).json()
    assert o["intent"] == "hors_sujet" and "maths" in o["text"]


def test_a_definition_never_shows_the_exercise_solved(client):
    ines = login(client, "ines")
    d = client.post("/api/tutor/ask", headers=ines, json={
        "activity": "E01", "steps": [], "attempt_id": str(uuid.uuid4()),
        "message": "c'est quoi une solution"}).json()
    assert all("3x + 5 = 20" not in s["text"] for s in d["sources"])


def test_teacher_preview_shows_the_trace(client):
    martin = login(client, "martin")
    r = client.post("/api/tutor/ask/preview", headers=martin, json={
        "activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"], "message": "je suis bloqué"}).json()
    assert [t["tool"] for t in r["trace"]] == ["route", "hint"]
    assert client.post("/api/tutor/ask", headers=martin, json={
        "activity": "E01", "attempt_id": str(uuid.uuid4())}).status_code == 403
