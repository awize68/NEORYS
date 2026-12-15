"""Capsules interactives : vérification des briques, cas opportuns du recommandeur, préparation par le LLM,
relecture par l'enseignant et parcours de l'élève (docs/10-capsules-interactives.md)."""
from __future__ import annotations

import copy
import json
from datetime import date, timedelta

import pytest

from app.core.capsules import verify
from app.core.recommender import CapsuleOffer, OpenRemediation, next_step
from tests.conftest import DATA_DIR

BRIQUES = sorted((DATA_DIR / "capsules").glob("*.json"))
BLOCKED = {"C1": "mastered", "C2": "mastered", "C3": "fragile"}


def brique(name: str = "maths-priorites-operatoires") -> dict:
    return json.loads((DATA_DIR / "capsules" / f"{name}.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- vérification par le code
@pytest.mark.parametrize("path", BRIQUES, ids=lambda p: p.stem)
def test_the_shipped_capsules_pass_the_checks(path):
    assert verify(json.loads(path.read_text(encoding="utf-8"))) == []


def test_a_wrong_calculation_is_caught_by_sympy():
    b = brique()
    b["quiz"][0]["options"][0]["t"] = "14"                       # « Combien vaut 7 + 3 × 2 ? » → 14 (faux)
    b["demonstration"]["etapes"][4]["ligne"] = "= 20"            # 23 − 4 ≠ 20
    problems = verify(b)
    assert any("quiz 1" in p and "13" in p for p in problems)
    assert any("étape 5" in p for p in problems)


def test_structural_problems_are_caught():
    b = brique()
    b["quiz"][1]["options"][0]["ok"] = True                      # deux bonnes réponses
    b["activites"][0]["items"][0]["texte"] = "12 − 2 × (3 + 1)"   # plus de cible
    b["situation"]["choix"][1]["err"] = "inconnue"               # erreur type non déclarée
    problems = verify(b)
    assert any(p.startswith("quiz 2") for p in problems)
    assert any("cible" in p for p in problems)
    assert any("inconnue" in p for p in problems)


# --------------------------------------------------------------------------- cas opportuns
def offer(target="M02", kind="misconception", decisions=(), next_review=None):
    return CapsuleOffer("cap-1", "Quand le sens de l'inégalité change-t-il ?", kind, target, list(decisions),
                        next_review)


ESCALATED = [OpenRemediation("escalate_to_teacher", "M02")]


def test_no_capsule_for_an_ordinary_exercise(pack):
    """Une capsule n'est jamais proposée pour un simple exercice : ni au départ, ni sur une première erreur
    (question discriminante), ni pendant la remédiation de l'erreur type."""
    caps = [offer()]
    assert next_step(pack, {}, set(), capsules=caps).kind == "progress"
    disc = [OpenRemediation("discriminating_activity", "M02", activity="E12")]
    s = next_step(pack, {}, set(), disc, capsules=caps, confidence_share=0)
    assert s.kind == "remediation" and s.activity == "E12"
    itv = [OpenRemediation("intervention", "M02", intervention="I02")]
    assert next_step(pack, {}, set(), itv, capsules=caps, confidence_share=0).kind == "remediation"


def test_a_chapter_error_that_resisted_remediation_gets_its_capsule(pack):
    s = next_step(pack, {}, set(), ESCALATED, capsules=[offer()], confidence_share=0)
    assert s.kind == "capsule" and s.rule == "capsule#1" and s.misconception == "M02" and s.activity is None
    assert "M02" in s.rationale and "M02" not in s.student_message
    # elle passe avant la remontée aux prérequis : la capsule porte sur le chapitre
    s = next_step(pack, BLOCKED, set(), ESCALATED, setbacks={"C3": 2}, capsules=[offer()], confidence_share=0)
    assert s.kind == "capsule"


def test_prerequisites_never_get_a_capsule_only_their_rappels(pack):
    kw = {"setbacks": {"C3": 2}, "prereq_results": {"P2": [True], "P3": [False]}, "confidence_share": 0}
    s = next_step(pack, BLOCKED, set(), capsules=[offer("P3", "prerequisite")], **kw)
    assert s.kind == "prerequisite" and s.prerequisite == "P3" and s.rule == "prereq#2"


def test_one_capsule_a_day_and_no_capsule_twice_once_passed(pack):
    kw = {"confidence_share": 0}
    assert next_step(pack, {}, set(), ESCALATED, capsules=[offer()], capsule_today=True, **kw).kind != "capsule"
    for d in ("valide", "consolidation"):
        assert next_step(pack, {}, set(), ESCALATED, capsules=[offer(decisions=[d])], **kw).kind != "capsule"


def test_a_capsule_to_redo_comes_back_once_at_its_review_date(pack):
    kw = {"confidence_share": 0}
    today = date(2026, 12, 15)
    later = offer(decisions=["remediation"], next_review=today + timedelta(days=1))
    assert next_step(pack, {}, set(), ESCALATED, capsules=[later], today=today, **kw).kind != "capsule"
    s = next_step(pack, {}, set(), ESCALATED, capsules=[later], today=today + timedelta(days=1), **kw)
    assert s.kind == "capsule" and "deuxième passage" in s.rationale
    twice = offer(decisions=["remediation", "remediation"], next_review=today)
    assert next_step(pack, {}, set(), ESCALATED, capsules=[twice], today=today, **kw).kind != "capsule"


# --------------------------------------------------------------------------- préparation par le LLM
def draft_from(b: dict) -> dict:
    """Sortie du LLM (schéma CapsuleDraft) équivalente à une brique écrite à la main."""
    trier = next((a for a in b["activites"] if a["type"] == "trier"), None)
    ordonner = next((a for a in b["activites"] if a["type"] == "ordonner"), None)
    acts = []
    if ordonner:
        acts.append({"geste": "ordonner", "consigne": ordonner["consigne"], "err": ordonner.get("err"),
                     "dans_l_ordre": ordonner["elements"]})
    if trier:
        cats = {c["id"]: c["nom"] for c in trier["categories"]}
        acts.append({"geste": "trier", "consigne": trier["consigne"], "err": trier.get("err"),
                     "cases": list(cats.values()),
                     "etiquettes": [{"t": e["t"], "case": cats[e["cat"]], "err": e.get("err"),
                                     "pourquoi": e.get("pourquoi")} for e in trier["elements"]]})
    return {"titre": b["titre"], "objectif": b["objectif"], "diagnostic": b["diagnostic"],
            "erreurs": [{"code": k, "libelle": v} for k, v in b["erreurs"].items()],
            "situation": {k: b["situation"][k] for k in ("texte", "question", "choix")},
            "methode_titre": b["methode"]["titre"], "regles": b["methode"]["regles"],
            "demonstration_sujet": b["demonstration"]["sujet"], "etapes": b["demonstration"]["etapes"],
            "activites": acts, "quiz": b["quiz"], "retenir": b["retenir"],
            "question_reformulation": b["question_reformulation"], "cited": []}


class ScriptedProvider:
    """Fournisseur de test : renvoie, dans l'ordre, les sorties préparées."""

    name, small_model = "scripted", False

    def __init__(self, outputs):
        self.outputs = list(outputs)

    def cache_identity(self):
        return None

    def complete_json(self, prompt, variables, schema):
        from app.llm.provider import LlmRawResult

        assert prompt.id == "generate_capsule" and variables["target_label"]
        return LlmRawResult(output=self.outputs.pop(0), model="scripted")


def test_a_draft_becomes_a_brique_that_passes_the_checks(pack):
    from app.llm.prompts import CapsuleDraft
    from app.services.capsules import to_brique

    b = to_brique(CapsuleDraft.model_validate(draft_from(brique())), pack, "misconception", "M01")
    assert verify(b) == []
    assert b["matiere"] == "Mathématiques" and b["besoin"] == pack.misconceptions["M01"].label
    assert b["cible"] == {"pack": pack.manifest.id, "type": "misconception", "code": "M01"}
    assert b["activites"][0]["type"] == "ordonner" and b["seuils"]["valide"] == 0.8


def test_prepared_capsules_are_checked_before_review(db, pack):
    from sqlalchemy import select

    from app import models as m
    from app.llm.provider import LlmService
    from app.services.capsules import prepare_capsules

    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == pack.manifest.id))
    good = draft_from(brique())
    bad = copy.deepcopy(good)
    bad["quiz"][0]["options"][1]["ok"] = True                    # deux bonnes réponses
    bad["cited"] = ["S9"]                                         # passage jamais fourni
    svc = LlmService(ScriptedProvider([good, bad]), db)
    report = prepare_capsules(db, pack, pack_row, svc, None, only="M01")
    report2 = prepare_capsules(db, pack, pack_row, svc, None, only="M03")
    assert (report.proposed, report2.rejected) == (1, 1)
    rows = {c.target_code: c for c in db.scalars(select(m.Capsule).where(m.Capsule.origin == "ai"))}
    assert rows["M01"].status == "proposed" and rows["M01"].llm_call_id
    assert rows["M03"].status == "rejected" and "quiz 1" in rows["M03"].guard and "S9" not in rows["M03"].guard
    assert "passage" in rows["M03"].guard
    # M02 a déjà sa capsule (livrée avec le pack) ; un prérequis n'en reçoit jamais : rien n'est préparé
    assert prepare_capsules(db, pack, pack_row, svc, None, only="M02").skipped == 1
    assert prepare_capsules(db, pack, pack_row, svc, None, only="P3").proposed == 0
    db.rollback()
    for c in db.scalars(select(m.Capsule).where(m.Capsule.origin == "ai")):
        db.delete(c)
    db.commit()


# --------------------------------------------------------------------------- de bout en bout
def test_teacher_reviews_then_student_meets_the_capsule_when_it_helps(seeded_db, pack):
    """La capsule M02 livrée avec le pack attend la relecture. Une fois validée, Tom ne la reçoit que quand
    l'erreur type M02 du chapitre a résisté à la remédiation (I02 déjà faite, signalée au professeur)."""
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from app import models as m
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    client = TestClient(app)

    def login(u):
        tok = client.post("/api/auth/login", json={"username": u, "password": "demo"}).json()["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    tom, prof = login("tom"), login("martin")
    course = "CRS-MATH-3A"
    sid = client.get("/api/auth/me", headers=tom).json()["id"]
    try:
        queue = client.get(f"/api/courses/{course}/review-queue", headers=prof).json()
        caps = queue["capsules"]
        assert [c["target"]["code"] for c in caps] == ["M02"] and not caps[0]["batch"]
        cid = caps[0]["id"]
        # pas encore validée : invisible pour l'élève
        assert client.get(f"/api/students/me/capsules/{cid}", headers=tom).status_code == 404
        preview = client.get(f"/api/courses/{course}/capsules/{cid}", headers=prof).json()
        assert preview["brique"]["chapitre"] == "Équations et inéquations du premier degré"
        r = client.post(f"/api/courses/{course}/capsules/{cid}/decision", headers=prof, json={"decision": "validate"})
        assert r.status_code == 200 and r.json()["status"] == "validated"
        assert client.post(f"/api/courses/{course}/capsules/{cid}/decision", headers=prof,
                           json={"decision": "reject"}).status_code == 409
        assert client.get(f"/api/courses/{course}/review-queue", headers=prof).json()["capsules"] == []

        def nxt():
            out = client.get(f"/api/students/{sid}/next", headers=prof).json()
            while out["kind"] == "confidence":
                act = pack.activities[out["activity"]]
                client.post("/api/students/me/attempts", headers=tom,
                            json={"activity": act.id, "steps": act.worked_solution})
                out = client.get(f"/api/students/{sid}/next", headers=prof).json()
            return out

        # au départ, rien ne justifie une capsule
        assert nxt()["kind"] != "capsule"
        # l'erreur M02 revient sur E10 alors que l'intervention I02 a déjà été faite → signalée → capsule
        client.post("/api/students/me/attempts", headers=tom, json={"activity": "E10", "steps": ["-2*x < 6", "x < -3"]})
        out = nxt()
        assert out["kind"] == "capsule" and out["capsule"] == cid and out["rule"] == "capsule#1", out
        assert out["misconception"] == "M02"
        mine = client.get("/api/students/me/next", headers=tom).json()
        assert mine["capsule"] == cid and mine["title"] and "rule" not in mine

        got = client.get(f"/api/students/me/capsules/{cid}", headers=tom).json()
        assert got["brique"]["quiz"] and got["passages"] == 0
        # un professeur ne peut pas enregistrer un résultat à la place de l'élève ; un résultat incomplet est refusé
        assert client.post(f"/api/students/{sid}/capsules/{cid}/results", headers=prof,
                           json={"payload": {}}).status_code == 403
        assert client.post(f"/api/students/me/capsules/{cid}/results", headers=tom,
                           json={"payload": {"statut": "en_cours"}}).status_code == 422
        payload = {"type": "capsule:resultat", "statut": "terminee", "decision": "valide",
                   "quiz": {"score": 5, "total": 5}, "erreurs_dominantes": [], "certitudes_erronees": 0}
        r = client.post(f"/api/students/me/capsules/{cid}/results", headers=tom, json={"payload": payload})
        assert r.status_code == 201 and r.json()["decision"] == "valide", r.text
        # capsule réussie : elle ne revient pas
        assert nxt()["kind"] != "capsule"
        listed = client.get(f"/api/courses/{course}/capsules", headers=prof).json()
        assert listed[0]["students"] == 1
        # trace xAPI de la capsule terminée (docs/11)
        with session_factory(seeded_db)() as db:
            st = db.scalar(select(m.XapiStatement.statement).where(m.XapiStatement.source_type == "capsule_result"))
            assert st["verb"]["id"].endswith("/completed") and st["result"]["success"] is True
            assert st["result"]["score"]["scaled"] == 1.0
    finally:
        with session_factory(seeded_db)() as db:
            reset_demo(db, DATA_DIR)


def test_demo_command_brings_tom_to_the_capsule_and_status_explains(seeded_db):
    """`demo-capsule` : capsule validée et Tom amené au cas qui la déclenche, sans LLM ; `capsules-status` le dit."""
    from app.db import session_factory
    from app.services import demo_capsule
    from app.services.seed import reset_demo

    try:
        with session_factory(seeded_db)() as db:
            before = demo_capsule.status(db)
            assert any("M02" in line and "à relire" in line for line in before)
            out = demo_capsule.prepare(db)
            assert out[-1].startswith("OK") and "M'exercer" in out[-1]
            assert any("capsule#1" in line for line in demo_capsule.status(db))
            assert demo_capsule.prepare(db)[-1].startswith("OK")  # relancer ne casse rien
    finally:
        with session_factory(seeded_db)() as db:
            reset_demo(db, DATA_DIR)
