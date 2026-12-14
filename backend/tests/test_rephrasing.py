"""Reformulation sourcée des indices : garde-fous, préparation à froid, validation enseignante, service instantané."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app import models as m
from app.ai.embeddings import LexicalEmbedder
from app.llm.provider import LlmProvider, LlmRawResult, LlmService, LlmUnavailable
from app.services.rephrasing import guard, passages_block, prepare_rephrasings


class FakeLlm(LlmProvider):
    """Reformule chaque indice selon une règle donnée ; garde les variables reçues pour les vérifier."""

    name = "fake"

    def __init__(self, make):
        self.make, self.seen = make, []

    def complete_json(self, prompt, variables, schema):
        self.seen.append((prompt.id, variables))
        out = self.make(variables)
        if out is None:
            raise LlmUnavailable("hors service")
        return LlmRawResult(output=out, model="fake-1")


def test_guards():
    hint = "Relis la ligne 2 : quelle opération as-tu faite des deux côtés ?"
    assert guard(hint, "Regarde bien la ligne 2 : as-tu fait la même chose à gauche et à droite ?", ["S1"],
                 ["S1", "S2"]) is None
    assert "nombre" in guard(hint, "Ajoute 5 des deux côtés.", [], [])
    assert "passage" in guard(hint, "Relis ta ligne 2 et la règle du cours.", ["S9"], ["S1"])
    assert "identique" in guard(hint, hint + " ", [], [])
    # la solution d'une inéquation, même écrite autrement, est refusée
    assert "solution" in guard("Compare les deux membres quand x > -3.", "Tu trouves x>-3 : c'est fini.", [], [],
                               "x > -3")


def test_passages_are_numbered_for_the_prompt():
    block, ids = passages_block([{"title": "2. Transformer", "text": "On ajoute le même nombre."},
                                 {"title": "3. Résoudre", "text": "On isole x."}])
    assert ids == ["S1", "S2"] and block.startswith("[S1] § 2. Transformer")


@pytest.fixture
def ctx(db):
    from app.api.common import load_pack_cached

    pack_row = db.scalar(select(m.ChapterPack))
    return load_pack_cached(db, pack_row), pack_row


def test_prepare_proposes_and_guards_reject(db, ctx):
    pack, pack_row = ctx

    def make(v):
        if "erreur" in v["hint"].lower() and "5" not in v["hint"]:
            return {"text": "Essaie avec 5.", "cited": []}  # ajoute un nombre : écartée
        return {"text": "Autrement dit : " + v["hint"].lower(), "cited": ["S1"]}

    llm = FakeLlm(make)
    report = prepare_rephrasings(db, pack, pack_row, LlmService(llm, db), LexicalEmbedder(), limit=6)
    assert report.proposed + report.rejected == 6 and report.failed == 0
    prompt_id, variables = llm.seen[0]
    assert prompt_id == "explain_with_sources" and "[S1] §" in variables["passages"]
    rows = list(db.scalars(select(m.PreparedRephrasing).where(m.PreparedRephrasing.pack_id == pack_row.id)))
    assert all(r.status == ("rejected" if r.guard else "proposed") for r in rows)
    assert any(r.sources and r.sources[0]["cited"] for r in rows if not r.guard)
    # relancer ne refait pas ce qui existe déjà
    again = prepare_rephrasings(db, pack, pack_row, LlmService(FakeLlm(make), db), LexicalEmbedder(), limit=0)
    assert again.proposed == 0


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


def test_teacher_validates_then_student_gets_it_instantly(client, seeded_db):
    from app.api.common import load_pack_cached
    from app.db import session_factory

    with session_factory(seeded_db)() as db:
        pack_row = db.scalar(select(m.ChapterPack))
        pack = load_pack_cached(db, pack_row)
        llm = FakeLlm(lambda v: {"text": "Dit autrement : " + v["hint"], "cited": ["S1"]})
        prepare_rephrasings(db, pack, pack_row, LlmService(llm, db), LexicalEmbedder())
        code = pack_row.code

    martin, ines = login(client, "martin"), login(client, "ines")
    lst = client.get(f"/api/packs/{code}/rephrasings?status=proposed", headers=martin).json()
    item = next(x for x in lst["items"] if x["ladder"] == "H-M01" and x["field"] == "nudge")
    assert item["current"] and item["model"] == "fake-1"
    assert client.get(f"/api/packs/{code}/rephrasings", headers=ines).status_code == 403
    r = client.post(f"/api/packs/{code}/rephrasings/{item['id']}/decision", headers=martin,
                    json={"decision": "modify", "text": "Regarde bien ce que tu as fait de chaque côté."})
    assert r.json()["status"] == "validated"

    hint = client.post("/api/tutor/hints", headers=ines, json={
        "activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"], "attempt_id": str(uuid.uuid4())}).json()
    assert hint["ladder"] == "H-M01" and hint["level"] == 1
    out = client.post(f"/api/tutor/hints/{hint['id']}/rephrase", headers=ines).json()
    assert out["rephrased"] and out["text"] == "Regarde bien ce que tu as fait de chaque côté."
    assert out["provenance"]["validated_by_teacher"]


def test_offline_rephrase_keeps_the_pack_text(client):
    ines = login(client, "ines")
    hint = client.post("/api/tutor/hints", headers=ines, json={
        "activity": "E02", "steps": ["x - 7 = 12", "x = 12 - 7"], "attempt_id": str(uuid.uuid4())}).json()
    out = client.post(f"/api/tutor/hints/{hint['id']}/rephrase", headers=ines).json()
    assert out["rephrased"] is False and out["text"] == hint["text"]


def test_live_rephrase_with_a_model_is_guarded(db, pack):
    from types import SimpleNamespace

    from app.services.rephrasing import rephrase_hint_request

    src = [{"title": "2. Transformer une équation", "text": "On ajoute le même nombre aux deux membres."}]
    row = SimpleNamespace(id=uuid.uuid4(), rephrased_text=None, ladder_id=None, llm_call_id=None,
                          text="Pour enlever un nombre d'un côté, quelle opération fais-tu de l'autre côté ?",
                          details={"sources": src})
    good = FakeLlm(lambda v: {"text": "Ton cours dit qu'on fait la même opération des deux côtés. Laquelle ?",
                              "cited": ["S1"]})
    out = rephrase_hint_request(db, row, pack, "E01", lambda: LlmService(good, db))
    assert out["rephrased"] and out["provenance"]["sources"][0]["title"].startswith("2.")
    assert "[S1] § 2. Transformer" in good.seen[0][1]["passages"]

    row.rephrased_text = None
    leak = FakeLlm(lambda v: {"text": "Fais l'opération inverse : tu trouveras x = 5.", "cited": []})
    out = rephrase_hint_request(db, row, pack, "E01", lambda: LlmService(leak, db))
    assert out["rephrased"] is False and out["text"] == row.text and out["guard"]
