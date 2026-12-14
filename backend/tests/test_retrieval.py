"""Recherche dans les cours (RAG) : plongements, indexation, recherche hybride, « Voir le cours » sous l'indice."""
from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import func, select

from app import models as m
from app.ai.embeddings import EmbeddingUnavailable, LexicalEmbedder, OllamaEmbedder, cosine
from app.ai.retrieval import Passage, Retriever, leaks_problem, linked_refs, sources_for
from app.models.referential import EMBEDDING_DIM
from app.packs.loader import split_markdown
from app.services.indexing import index_resource
from app.services.retrieval_eval import evaluate_retrieval


# --------------------------------------------------------------------------- sans base
def test_course_anchors_are_the_explicit_ones(pack):
    anchors = {a for k, a, _ in split_markdown(pack.course_markdown) if k == "heading"}
    assert {"1-vocabulaire", "2-transformations", "7-problemes"} <= anchors
    # toutes les provenances « course.md#… » du pack désignent une ancre qui existe
    refs = {c.source_ref.split("#")[1] for c in pack.concepts.values() if c.source_ref}
    refs |= {mt.source_ref.split("#")[1] for mt in pack.methods.values() if mt.source_ref}
    assert refs <= anchors
    heading = next(t for k, a, t in split_markdown(pack.course_markdown) if a == "2-transformations")
    assert heading == "2. Transformer une équation"


def test_lexical_embedder_is_deterministic_and_fits_the_column():
    e = LexicalEmbedder()
    a, b, c = e.embed(["Transposer un terme sans changer son signe", "transposé : changer le signe du terme",
                       "Représenter sur une droite graduée"])
    assert len(a) == EMBEDDING_DIM and a == e.embed(["Transposer un terme sans changer son signe"])[0]
    assert cosine(a, b) > cosine(a, c)


def _ollama(handler) -> OllamaEmbedder:
    return OllamaEmbedder("http://ollama.test", "bge-m3", batch=2,
                          client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_ollama_embedder_batches_and_checks_dimensions():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = __import__("json").loads(req.content)
        calls.append(body)
        assert req.url.path == "/api/embed" and body["model"] == "bge-m3"
        return httpx.Response(200, json={"embeddings": [[0.1] * EMBEDDING_DIM for _ in body["input"]]})

    e = _ollama(handler)
    assert len(e.embed(["a", "b", "c"])) == 3 and [len(c["input"]) for c in calls] == [2, 1]
    assert e.model_id == "ollama:bge-m3"

    bad = _ollama(lambda req: httpx.Response(200, json={"embeddings": [[0.1] * 384]}))
    with pytest.raises(EmbeddingUnavailable, match="dimension"):
        bad.embed(["a"])


def test_ollama_down_is_not_retried_at_every_hint():
    n = {"calls": 0}

    def handler(req):
        n["calls"] += 1
        raise httpx.ConnectError("refused")

    e = _ollama(handler)
    for _ in range(3):
        with pytest.raises(EmbeddingUnavailable):
            e.embed(["a"])
    assert n["calls"] == 1


def test_links_follow_the_referential(pack):
    refs = linked_refs(pack, "misconception", "M01")
    assert ("course.md", "2-transformations") in refs
    assert refs[("course.md", "2-transformations")][:2] == ["M01", "C2"]


def test_a_passage_that_solves_the_exercise_itself_is_never_shown(pack):
    e01 = pack.activities["E01"]
    vocab = Passage("course.md", "Cours", "1-vocabulaire", "1. Vocabulaire",
                    "Exemple. 5 est solution de 3x + 5 = 20 car 3 × 5 + 5 = 20.")
    assert leaks_problem(vocab, e01)
    assert not leaks_problem(vocab, pack.activities["E02"])


def test_retrieval_eval_runs_offline(pack):
    report = evaluate_retrieval(pack, LexicalEmbedder())
    assert len(report.cases) == len(pack.misconceptions) + len(pack.competencies)
    assert report.recall() >= 0.8  # repli lexical ; bge-m3 se mesure avec --embed ollama


# --------------------------------------------------------------------------- base
@pytest.fixture
def ctx(db):
    from app.api.common import load_pack_cached

    pack_row = db.scalar(select(m.ChapterPack))
    course = db.scalar(select(m.Course).where(m.Course.code == "CRS-MATH-3A"))
    return load_pack_cached(db, pack_row), pack_row, course


def test_pack_course_is_indexed_at_load(db, ctx):
    _, pack_row, _ = ctx
    res = db.scalar(select(m.Resource).where(m.Resource.code == f"{pack_row.code}:course"))
    n = db.scalar(select(func.count()).select_from(m.ResourceChunk).where(
        m.ResourceChunk.resource_id == res.id, m.ResourceChunk.embedding_model == "lexical:v1"))
    assert n > 30
    assert index_resource(db, res, LexicalEmbedder()).embedded == 0  # déjà à jour : rien n'est recalculé


def test_hybrid_search_puts_linked_sections_first(db, ctx):
    pack, pack_row, course = ctx
    r = Retriever(db, pack, pack_row, course, LexicalEmbedder())
    found = r.for_object("misconception", "M01", k=2)
    assert found[0].anchor == "2-transformations" and found[0].found_by == "link"
    assert found[0].title == "2. Transformer une équation" and "**" not in found[0].text
    # sans modèle de plongement, les liens suffisent
    assert {p.anchor for p in Retriever(db, pack, pack_row, course, None).for_object("competency", "C6", k=5)} \
        >= {"4-verifier", "6-representer"}


def test_only_validated_resources_of_the_course_are_searched(db, ctx):
    pack, pack_row, course = ctx
    r = Retriever(db, pack, pack_row, course, LexicalEmbedder())
    assert all(res.processing_status == "validated" for res in r.resources.values())
    assert all(res.course_id in (None, course.id) for res in r.resources.values())


def test_sources_for_a_hint_skip_the_exercise_itself(db, ctx):
    pack, pack_row, course = ctx
    r = Retriever(db, pack, pack_row, course, LexicalEmbedder())
    out = sources_for(r, pack.activities["E01"], None, "C1", k=5)
    assert out and all("3x + 5 = 20" not in s["text"] for s in out)


def test_the_hint_shows_where_to_look_in_the_course(seeded_db):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"username": "ines", "password": "demo"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    r = client.post("/api/tutor/hints", headers=h, json={
        "activity": "E01", "steps": ["3x + 5 = 20", "3x = 20 + 5"], "attempt_id": str(uuid.uuid4())})
    assert r.status_code == 201, r.text
    src = r.json()["details"]["sources"]
    assert src[0]["anchor"] == "2-transformations" and src[0]["found_by"] == "link"
    assert "via" in src[0] and src[0]["via"][0] == "M01"
