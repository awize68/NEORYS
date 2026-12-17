"""Hors connexion (lot S5) : paquet du chapitre, moteur léger, file d'envoi rejouable sans doublon."""

import json
import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.domain_engines.algebra_linear.engine import answer_set, light_hash, solution_key


def _client():
    from app.main import app
    from tests.test_hints import login

    client = TestClient(app)
    return client, login(client, "ines")


def test_solution_keys_are_canonical():
    assert solution_key(answer_set("x > -3")) == "gt:-3/1"
    assert solution_key(answer_set("x ≤ 2/3")) == "le:2/3"
    assert solution_key(answer_set("x = 1,5")) == "eq:3/2"
    assert solution_key(answer_set("2x + 1 > 2x")) == "all"
    assert solution_key(answer_set("x + 1 < x")) == "none"


def test_light_hash_matches_the_browser_engine():
    # Mêmes valeurs que frontend/src/offline/light.ts (lightHash("abc", ...)), calculées dans le navigateur.
    assert light_hash("abc", "gt:-3/1") == "876b8c1e1683587f"
    assert light_hash("abc", "eq:3/2") == "4783a3db2dc60d57"
    assert light_hash("abc", "ge:-1/2") == "42e75e1ece51fd8a"


def test_bundle_never_contains_the_expected_answer(seeded_db):
    client, ines = _client()
    b = client.get("/api/offline/bundle", headers=ines).json()
    assert b["engine"]["light"] == "1" and b["activities"]
    e01 = b["activities"]["E01"]  # 3x + 5 = 20, solution x = 5
    kit = e01["check"]
    assert kit["answer"] == light_hash(kit["salt"], "eq:5/1")
    assert "_samples" not in kit
    assert e01["hints"]["stuck"][0]["level"] == 1
    assert [h["level"] for h in e01["hints"]["error"]][:2] == [1, 2]
    text = json.dumps(b)
    assert "x = 5" not in text and "worked_solution" not in text
    assert "/api/home" in b["prefetch"]
    # un enseignant n'a pas de paquet élève
    from tests.test_hints import login

    assert client.get("/api/offline/bundle", headers=login(client, "martin")).status_code == 403


def test_sync_is_replayable_and_the_server_has_the_last_word(seeded_db):
    from app import models as m
    from app.db import session_factory

    client, ines = _client()
    now = datetime.now(UTC).isoformat()
    attempt = str(uuid.uuid4())
    good, bad = str(uuid.uuid4()), str(uuid.uuid4())
    body = {
        "hints": [{"id": str(uuid.uuid4()), "occurred_at": now, "attempt_id": attempt, "activity": "E01", "level": 1,
                   "situation": "stuck", "text": "Relis l'énoncé."}],
        "events": [
            {"id": good, "occurred_at": now, "activity": "E01", "final_answer": "x = 5", "attempt_id": attempt,
             "offline": {"correct": True, "engine": "algebra.linear_1var-light@1"}},
            # le téléphone s'est trompé : le serveur compte, l'écart est journalisé
            {"id": bad, "occurred_at": now, "activity": "E01", "final_answer": "x = 7",
             "offline": {"correct": True, "engine": "algebra.linear_1var-light@1"}},
            {"id": str(uuid.uuid4()), "occurred_at": now, "activity": "ZZZ", "final_answer": "1"},
        ],
    }
    r = client.post("/api/offline/sync", json=body, headers=ines)
    assert r.status_code == 200, r.text
    out = r.json()
    status = {e["id"]: e for e in out["events"]}
    assert status[good]["status"] == "created" and status[good]["correct"] is True and not status[good]["diverged"]
    assert status[bad]["correct"] is False and status[bad]["diverged"] is True
    assert sum(1 for e in out["events"] if e["status"] == "rejected") == 1
    assert out["hints"][0]["status"] == "created"
    again = client.post("/api/offline/sync", json=body, headers=ines).json()
    assert {e["status"] for e in again["events"] if e["id"] in (good, bad)} == {"duplicate"}
    assert again["hints"][0]["status"] == "duplicate"
    with session_factory(seeded_db)() as db:
        ev = db.get(m.LearningEvent, uuid.UUID(good))
        assert ev.client_meta["source"] == "offline" and ev.client_meta["attempt_id"] == attempt
        assert db.scalar(select(m.AuditLog).where(m.AuditLog.action == "offline.divergence",
                                                  m.AuditLog.object_id == uuid.UUID(bad))) is not None

