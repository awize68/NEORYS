"""Module 2 : lecture des documents, extraction IA validée par schéma, citations vérifiées,
validation enseignante et fusion dans le référentiel avec provenance."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.llm.anthropic_provider import ClaudeProvider, strict_schema
from app.llm.prompts import PROMPTS, DocumentExtraction
from app.llm.provider import LlmService, LlmUnavailable, OfflineProvider
from app.services.documents import locate_quote, parse_document
from tests.conftest import DATA_DIR

COURSE_DOCX = DATA_DIR / "demo" / "documents" / "cours-equations.docx"


# --------------------------------------------------------------------------- lecture sans IA (F2.2)
def test_docx_is_split_into_anchored_blocks():
    chunks = parse_document(COURSE_DOCX.read_bytes(), ".docx")
    kinds = [c.kind for c in chunks]
    assert [c.anchor for c in chunks[:3]] == ["b001", "b002", "b003"]
    assert kinds[0] == "heading" and "table" in kinds
    assert kinds.count("exercise") == 15  # un bloc par exercice de la section « Exercices »
    objectives = next(c for c in chunks if c.anchor == "b003")
    assert objectives.kind == "list" and len(objectives.text.splitlines()) == 6


def _make_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Inéquations", fontsize=20)
    page.insert_text((72, 110), "Une inéquation est une inégalité dans laquelle figure une inconnue.", fontsize=11)
    page.insert_text((72, 150), "Exercices", fontsize=20)
    page.insert_text((72, 185), "- Résoudre -2x < 6.", fontsize=11)
    page.insert_text((72, 200), "- Résoudre 3x > 9.", fontsize=11)
    return doc.tobytes()


def test_pdf_headings_paragraphs_and_exercises():
    chunks = parse_document(_make_pdf(), ".pdf")
    assert [c.kind for c in chunks] == ["heading", "paragraph", "heading", "exercise", "exercise"]
    assert chunks[1].locator["page"] == 1
    assert chunks[3].text == "Résoudre -2x < 6."


def test_quote_location_tolerates_typography():
    text = "Point de vigilance. « Faire passer un terme de l’autre côté » n’est qu’un raccourci."
    span = locate_quote("faire passer un terme de l'autre  côté", text)
    assert span is not None and text[span[0]:span[1]] == "Faire passer un terme de l’autre côté"
    assert locate_quote("une phrase qui n'existe pas", text) is None


# --------------------------------------------------------------------------- fournisseur Claude
def test_strict_schema_closes_objects():
    sch = strict_schema(DocumentExtraction.model_json_schema())
    el = sch["$defs"]["ExtractedElement"]
    assert el["additionalProperties"] is False and set(el["required"]) == set(el["properties"])
    assert "maxLength" not in json.dumps(sch)


class _FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class _FakeClient:
    def __init__(self, msg):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))
        self.msg = msg

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeStream(self.msg)


def _msg(text, stop="end_turn"):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0)
    return SimpleNamespace(stop_reason=stop, model="claude-opus-5-5", usage=usage,
                           content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)])


def test_claude_provider_request_and_validation():
    payload = {"elements": [{"kind": "concept", "label": "Inéquation", "content": "", "source_block": "b031",
                             "source_quote": "Une inéquation", "match_code": "K09", "rationale": ""}]}
    client = _FakeClient(_msg(json.dumps(payload)))
    svc = LlmService(ClaudeProvider(client=client))
    out, _ = svc.run("extract_course_structure", {"title": "t", "level": "3e", "chunks": "[b001] x",
                                                  "catalog": "", "_replay_key": "abc"})
    assert out.elements[0].match_code == "K09"
    kw = client.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"]["format"]["type"] == "json_schema" and kw["fallbacks"] == "default"
    assert kw["system"] and "_replay_key" not in kw["messages"][0]["content"]


def test_claude_refusal_is_never_used():
    svc = LlmService(ClaudeProvider(client=_FakeClient(_msg("", stop="refusal"))))
    with pytest.raises(LlmUnavailable):
        svc.run("extract_course_structure", {"title": "t", "level": "", "chunks": "", "catalog": ""})


def test_offline_without_recording_is_explicit():
    with pytest.raises(LlmUnavailable, match="enregistrement"):
        LlmService(OfflineProvider(DATA_DIR / "llm_recordings")).run(
            "extract_course_structure", {"title": "t", "level": "", "chunks": "", "catalog": "", "_replay_key": "x"})


def test_prompt_is_versioned():
    assert PROMPTS["extract_course_structure"].version == 2


# --------------------------------------------------------------------------- évaluation (RG-M2-04)
def test_eval_on_reference_recording_finds_c1_to_c6(pack):
    from app.services.extraction_eval import evaluate_extraction

    rep = evaluate_extraction(COURSE_DOCX, pack, OfflineProvider(DATA_DIR / "llm_recordings"))
    assert rep.tables["competency"].found == ["C1", "C2", "C3", "C4", "C5", "C6"]
    assert rep.tables["prerequisite"].recall == 1.0
    assert rep.sourced == rep.elements


# --------------------------------------------------------------------------- chaîne complète (API + base)
@pytest.fixture
def client(seeded_db):
    from fastapi.testclient import TestClient

    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db, DATA_DIR)


def _login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


BASE = "/api/courses/CRS-MATH-3A/resources"


def _upload(client, h, data=None, name="cours-equations.docx"):
    data = data if data is not None else COURSE_DOCX.read_bytes()
    return client.post(BASE, headers=h, files={"file": (name, data, "application/octet-stream")})


def _item(detail, label):
    return next(i for i in detail["items"] if i["label"] == label)


def test_import_extract_validate_and_merge(client):
    h = _login(client, "martin")
    listed = {r["code"]: r for r in client.get(BASE, headers=h).json()["resources"]}
    assert listed["RES-COURS"]["status"] == "pending"  # importé par la démo, pas encore analysé
    r = _upload(client, h)
    # même fichier déjà présent dans le cours : pas de doublon (RG-M2-03)
    assert r.status_code == 201 and r.json()["created"] is False
    res = r.json()["resource"]
    assert res["code"] == "RES-COURS" and res["version"] == 1

    r = client.post(f"{BASE}/{res['id']}/extract", headers=h)
    assert r.status_code == 202
    d = client.get(f"{BASE}/{res['id']}", headers=h).json()
    assert d["resource"]["status"] == "extracted"
    assert len(d["items"]) == 51 and {i["status"] for i in d["items"]} == {"proposed"}
    assert d["runs"][0]["model"] == "replay:enregistrement-de-reference-manuel"
    # relancer sans forcer ne duplique rien
    client.post(f"{BASE}/{res['id']}/extract", headers=h)
    assert len(client.get(f"{BASE}/{res['id']}", headers=h).json()["items"]) == 51

    # tant que rien n'est validé, le référentiel (et donc le tuteur) est inchangé (RG-T03)
    ref = client.get("/api/packs/maths-equations-inequations-1/referential", headers=h).json()
    assert len(ref["concepts"]) == 13 and all(not c["sources"] for c in ref["competencies"])

    # rattacher un objectif à la compétence existante C3
    c3 = _item(d, "Résoudre une équation du premier degré et vérifier la solution")
    assert c3["match"]["code"] == "C3" and c3["source"]["sourced"]
    r = client.post(f"/api/extracted-items/{c3['id']}/decision", headers=h, json={"decision": "validate"})
    assert r.status_code == 200 and r.json()["item"]["merged"] == {"table": "competency", "code": "C3"}

    # nouvelle notion : modifiée par l'enseignant puis créée dans le référentiel
    bal = _item(d, "Image de la balance")
    assert bal["match"] is None
    r = client.post(f"/api/extracted-items/{bal['id']}/decision", headers=h,
                    json={"decision": "modify", "label": "Image de la balance (équilibre)", "kind": "concept",
                          "content": bal["content"], "as_new": True})
    assert r.status_code == 200, r.text
    assert r.json()["item"]["merged"]["code"] == "K14" and r.json()["item"]["edited"] is True

    # rejeter un élément
    ex = _item(d, "Résoudre x − 7 = 12")
    assert client.post(f"/api/extracted-items/{ex['id']}/decision", headers=h,
                       json={"decision": "reject"}).json()["item"]["status"] == "rejected"

    ref = client.get("/api/packs/maths-equations-inequations-1/referential", headers=h).json()
    k14 = next(c for c in ref["concepts"] if c["code"] == "K14")
    assert k14["label"] == "Image de la balance (équilibre)"
    assert k14["validation_status"] == "validated" and k14["provenance_type"] == "ai"
    assert k14["provenance_ref"].endswith("#b015") and k14["sources"][0]["anchor"] == "b015"
    c3ref = next(c for c in ref["competencies"] if c["code"] == "C3")
    assert c3ref["sources"][0]["quote"].startswith("résoudre une équation du premier degré")

    # un élève n'accède pas aux ressources
    assert client.get(BASE, headers=_login(client, "ines")).status_code == 403


def test_unsourced_item_needs_explicit_confirmation(client, db):
    from sqlalchemy import select

    from app import models as m

    h = _login(client, "martin")
    res = _upload(client, h).json()["resource"]
    client.post(f"{BASE}/{res['id']}/extract", headers=h)
    d = client.get(f"{BASE}/{res['id']}", headers=h).json()
    it = _item(d, "Inéquation")
    row = db.scalar(select(m.ExtractedItem).where(m.ExtractedItem.id == __import__("uuid").UUID(it["id"])))
    row.sourced = False
    db.commit()
    r = client.post(f"/api/extracted-items/{it['id']}/decision", headers=h, json={"decision": "validate"})
    assert r.status_code == 409 and "non sourcé" in r.json()["detail"]
    r = client.post(f"/api/extracted-items/{it['id']}/decision", headers=h,
                    json={"decision": "validate", "confirm_unsourced": True})
    assert r.status_code == 200 and r.json()["item"]["merged"]["code"] == "K09"


def test_new_version_and_failed_extraction_without_recording(client):
    h = _login(client, "martin")
    v1 = _upload(client, h).json()["resource"]
    v2 = _upload(client, h, data=COURSE_DOCX.read_bytes() + b"\0").json()
    # un octet de plus : fichier illisible, mais versionné dans la même lignée
    assert v2["resource"]["version"] == 2 and v2["resource"]["lineage_id"] == v1["lineage_id"]
    assert v2["resource"]["status"] in ("failed", "pending")

    md = "# Équations\n\nUne équation est une égalité.\n".encode()
    r = _upload(client, h, data=md, name="notes.md").json()["resource"]
    client.post(f"{BASE}/{r['id']}/extract", headers=h)
    d = client.get(f"{BASE}/{r['id']}", headers=h).json()["resource"]
    assert d["status"] == "failed" and "enregistrement" in d["error"]
    assert d["last_run"]["status"] == "failed"


def test_pack_reload_keeps_merged_objects(client, db):
    from sqlalchemy import select

    from app import models as m
    from app.packs.loader import load_pack

    h = _login(client, "martin")
    res = _upload(client, h).json()["resource"]
    client.post(f"{BASE}/{res['id']}/extract", headers=h)
    bal = _item(client.get(f"{BASE}/{res['id']}", headers=h).json(), "Image de la balance")
    client.post(f"/api/extracted-items/{bal['id']}/decision", headers=h, json={"decision": "validate"})
    load_pack(db, DATA_DIR / "packs" / "maths-equations-inequations-1")
    db.flush()
    k14 = db.scalar(select(m.Concept).where(m.Concept.code == "K14"))
    assert k14.validation_status == "validated"
