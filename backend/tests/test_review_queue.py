"""File « À valider » : validation en lot de ce qui est sûr, le reste une par une, tout tracé."""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app import models as m

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
COURSE_DOCX = DATA_DIR / "demo" / "documents" / "cours-equations.docx"
BASE = "/api/courses/CRS-MATH-3A"
QUEUE = f"{BASE}/review-queue"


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


def _extract(client, h):
    res = next(r for r in client.get(f"{BASE}/resources", headers=h).json()["resources"] if r["code"] == "RES-COURS")
    assert client.post(f"{BASE}/resources/{res['id']}/extract", headers=h).status_code == 202
    return res


def _add_rephrasing(db, *, changed=False):
    from app.api.common import load_pack_cached
    from app.services.rephrasing import text_hash

    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == "maths-equations-inequations-1"))
    pack = load_pack_cached(db, pack_row)
    code, hint = next((c, h) for c, h in sorted(pack.hints.items()) if (h.nudge or "").strip())
    ladder = db.scalar(select(m.HintLadder).where(m.HintLadder.pack_id == pack_row.id, m.HintLadder.code == code))
    src = hint.nudge.strip() + (" (ancienne version)" if changed else "")
    row = m.PreparedRephrasing(pack_id=pack_row.id, ladder_id=ladder.id, field="nudge", source_text=src,
                               source_hash=text_hash(src), text="Autrement dit : " + src.lower(), status="proposed")
    db.add(row)
    db.commit()
    return row.id


def test_queue_separates_batch_from_one_by_one(client, db):
    h = _login(client, "martin")
    _extract(client, h)
    ok_id, changed_id = _add_rephrasing(db), _add_rephrasing(db, changed=True)
    q = client.get(QUEUE, headers=h).json()
    # + la capsule du chapitre (erreur type M02) livrée avec le pack, toujours relue une par une
    assert q["counts"] == {"total": 54, "batch": 50, "individual": 4}
    assert [c["target"]["code"] for c in q["capsules"]] == ["M02"] and not q["capsules"][0]["batch"]
    one_by_one = {i["label"]: i["reason"] for i in q["items"] if not i["batch"]}
    assert one_by_one == {"Image de la balance": "créerait un nouvel objet dans le référentiel",
                          "Utiliser une équation ou une inéquation pour résoudre un problème":
                          "créerait un nouvel objet dans le référentiel"}
    reph = {r["id"]: r for r in q["rephrasings"]}
    assert reph[str(ok_id)]["batch"] and not reph[str(changed_id)]["batch"]
    # un élève n'y a pas accès
    assert client.get(QUEUE, headers=_login(client, "ines")).status_code == 403


def test_batch_validation_merges_and_is_traced(client, db):
    h = _login(client, "martin")
    res = _extract(client, h)
    reph_id = _add_rephrasing(db)
    q = client.get(QUEUE, headers=h).json()
    batch = [i["id"] for i in q["items"] if i["batch"]]
    keep_aside = batch.pop()  # l'enseignante décoche un élément : il reste à valider
    r = client.post(f"{QUEUE}/validate", headers=h, json={"extracted_items": batch, "rephrasings": [str(reph_id)]})
    assert r.status_code == 200, r.text
    assert r.json()["validated"] == {"extracted_items": 48, "rephrasings": 1}

    q2 = client.get(QUEUE, headers=h).json()
    assert q2["counts"] == {"total": 4, "batch": 1, "individual": 3}
    assert [i["id"] for i in q2["items"] if i["batch"]] == [keep_aside]
    # fusion dans le référentiel, avec le passage source (traçabilité)
    ref = client.get("/api/packs/maths-equations-inequations-1/referential", headers=h).json()
    c3 = next(c for c in ref["competencies"] if c["code"] == "C3")
    assert c3["sources"] and c3["sources"][0]["resource"]
    # chaque élément porte sa décision : qui, quand, « en lot »
    v = db.scalar(select(m.Validation).where(m.Validation.object_id == uuid.UUID(batch[0])))
    assert v.decision == "validate" and v.comment and "en lot" in v.comment
    log = db.scalar(select(m.AuditLog).where(m.AuditLog.action == "review_queue.validate_batch"))
    assert len(log.details["extracted_items"]) == 48
    assert db.get(m.PreparedRephrasing, reph_id).status == "validated"
    assert client.get(f"{BASE}/resources/{res['id']}", headers=h).json()["resource"]["status"] == "extracted"


def test_batch_refuses_what_must_be_reviewed_one_by_one(client):
    h = _login(client, "martin")
    _extract(client, h)
    q = client.get(QUEUE, headers=h).json()
    new_obj = next(i for i in q["items"] if not i["batch"])
    safe = next(i for i in q["items"] if i["batch"])
    r = client.post(f"{QUEUE}/validate", headers=h, json={"extracted_items": [safe["id"], new_obj["id"]]})
    assert r.status_code == 409 and "un par un" in r.json()["detail"]
    # tout ou rien : l'élément sûr n'a pas été validé non plus
    assert client.get(QUEUE, headers=h).json()["counts"]["total"] == 52
    assert client.post(f"{QUEUE}/validate", headers=h, json={}).status_code == 422
