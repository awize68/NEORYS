"""IA explicative pour les parents (« Comprendre ») : réponses du guide, garde-fous, langue, accès, appel à l'IA."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.llm.provider import LlmProvider, LlmRawResult
from app.services import demo_moodle, demo_parents, parent_explain


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")  # notes : Inès 7 et 12
        demo_parents.add(db)
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def mum(client):
    h = login(client, "samira.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    return h, kid


def ask(client, mum, topic, lang="fr", **kw):
    h, kid = mum
    r = client.post(f"/api/parent/children/{kid}/explain", json={"topic": topic, **kw},
                    headers={**h, "Accept-Language": lang})
    assert r.status_code == 200, r.text
    return r.json()


def test_ready_made_questions_use_the_child_data(client, mum):
    h, kid = mum
    menu = client.get(f"/api/parent/children/{kid}/explain", headers=h).json()
    assert menu["child"] == "Inès" and menu["grades"][0]["below"] and menu["grades"][0]["score"] == 7
    out = ask(client, mum, "overview")
    assert out["source"] == "guide" and not out["contact_teacher"]
    assert "Inès" in out["answer"] and "7" in out["answer"] and "10/20" in out["answer"]
    grade = ask(client, mum, "grade", grade_id=menu["grades"][0]["id"])["answer"]
    assert "7/20" in grade and "sous le seuil" in grade and "révision" in grade
    comp = ask(client, mum, "competencies")["answer"]
    assert "compétence" in comp and "Maîtrisée" in comp and "fin d'année" in comp
    assert "indices" in ask(client, mum, "tutor")["answer"]
    assert ask(client, mum, "home")["answer"].count("- ") == 5


def test_answers_in_the_parent_language(client, mum):
    ar = ask(client, mum, "overview", lang="ar")["answer"]
    assert "عتبة" in ar and "Inès" in ar
    assert "pass mark" in ask(client, mum, "overview", lang="en")["answer"]


def test_sensitive_questions_go_to_the_school_not_the_ai(client, mum, monkeypatch):
    called = []
    monkeypatch.setattr(parent_explain, "_provider_allowed", lambda db, s: called.append(1) or None)
    out = ask(client, mum, "question", question="Ma fille se fait harceler, que faire ?")
    assert out["contact_teacher"] and "établissement" in out["answer"] and not called
    # Sans IA, une question libre reçoit la réponse du guide la plus proche.
    assert ask(client, mum, "question", question="Comment l'aider à la maison ?")["answer"].count("- ") == 5


class FakeAi(LlmProvider):
    name = "fake"

    def __init__(self):
        self.seen = []

    def complete_json(self, prompt, variables, schema):
        self.seen.append((prompt, variables))
        return LlmRawResult(output={"answer": "Réponse de l'IA.", "contact_teacher": False}, model="fake")


def test_free_question_goes_to_the_ai_with_only_the_child_facts(client, mum, monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(parent_explain, "_provider_allowed", lambda db, s: fake)
    out = ask(client, mum, "question", lang="ar", question="Pourquoi 7 ?")
    assert out == {"answer": "Réponse de l'IA.", "contact_teacher": False, "source": "ai"}
    prompt, v = fake.seen[0]
    assert prompt.id == "explain_for_parent" and v["language"].startswith("arabe") and v["child"] == "Inès"
    assert "(élève A)" not in v["facts"] and "Benali" not in v["facts"]
    assert "aucun avis sur un professeur" in prompt.system
    # Les questions toutes faites ne passent pas par l'IA.
    assert ask(client, mum, "overview")["source"] == "guide" and len(fake.seen) == 1


def test_access(client, mum):
    h, kid = mum
    karim = login(client, "karim.benali@exemple.ma")
    kid_k = client.get("/api/parent/children", headers=karim).json()["children"][0]["id"]
    assert client.post(f"/api/parent/children/{kid_k}/explain", json={"topic": "overview"},
                       headers=karim).status_code == 403  # pas encore d'accord de suivi
    other = login(client, "julie.martin@exemple.fr")
    assert client.post(f"/api/parent/children/{kid}/explain", json={"topic": "overview"},
                       headers=other).status_code in (403, 404)
    assert client.post(f"/api/parent/children/{kid}/explain", json={"topic": "overview"},
                       headers=login(client, "martin")).status_code == 403
    assert client.post(f"/api/parent/children/{kid}/explain", json={"topic": "nope"}, headers=h).status_code == 422
