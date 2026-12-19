"""Traces xAPI 1.0.3 (Experience API), écrites dès qu'une trace d'apprentissage est enregistrée (docs/11).

Pourquoi dès maintenant : un modèle appris de la maîtrise (BKT, puis DKT) s'entraîne sur une longue suite
d'observations « élève, compétence, réussite, aide reçue, moment ». Ce qui n'est pas tracé aujourd'hui ne pourra pas
servir demain. Le format xAPI est le standard des LRS (Ralph, Learning Locker...) : les traces pourront y être
envoyées telles quelles, sans réécriture.

Cinq déclarations, une par trace source, avec un identifiant déterministe (uuid5) : réécrire est sans effet.
- réponse à un exercice : verbe ADL `answered`, résultat (réussite, indice le plus précis reçu, erreur type) ;
- indice demandé (niveaux 1 à 4) : verbe NEORYS `requested-hint` ;
- solution affichée (porte de sortie) : verbe NEORYS `viewed-solution` ;
- capsule terminée : verbe ADL `completed`, score et décision (acquis, presque acquis, à reprendre) ;
- copie d'annale rendue (entraînement ou examen blanc) : verbe ADL `completed`, score au rendu et résultat de chaque
  question, avec l'aide reçue (docs/20, docs/28).
Chaque déclaration porte les compétences en jeu (`knowledge-components`), l'unité d'un modèle BKT.

Protection des données (élèves mineurs) : l'élève est un pseudonyme (HMAC d'une clé serveur), sans nom ni
identifiant ENT ; les lignes écrites par l'élève ne sont pas recopiées (XAPI_INCLUDE_RESPONSES pour l'activer).
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import IO, Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import models as m
from app.config import Settings, get_settings

XAPI_VERSION = "1.0.3"
NAMESPACE = uuid.UUID("6f1d3b1e-7c55-4c3a-9a7e-0e8e5a1f2c11")
ANSWERED = "http://adlnet.gov/expapi/verbs/answered"
COMPLETED = "http://adlnet.gov/expapi/verbs/completed"
SOLUTION_LEVEL = 5


def _base(s: Settings) -> str:
    return s.xapi_iri_base.rstrip("/")


def verb_iri(s: Settings, name: str) -> str:
    return ANSWERED if name == "answered" else f"{_base(s)}/verbs/{name}"


def ext(s: Settings, name: str) -> str:
    return f"{_base(s)}/extensions/{name}"


def pseudonym(user_id: uuid.UUID, s: Settings | None = None) -> str:
    """Pseudonyme stable de l'élève dans les traces : HMAC-SHA256 tronqué, non réversible sans la base."""
    s = s or get_settings()
    key = (s.xapi_pseudonym_key or hmac.new(s.jwt_secret.encode(), b"neorys-xapi-pseudonym",
                                            hashlib.sha256).hexdigest()).encode()
    return hmac.new(key, str(user_id).encode(), hashlib.sha256).hexdigest()[:32]


def statement_id(source_type: str, source_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{source_type}:{source_id}")


def _iso(d: datetime) -> str:
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC).isoformat(timespec="milliseconds") \
        .replace("+00:00", "Z")


class _Lookup:
    """Codes et libellés du référentiel, lus une fois par lot."""

    def __init__(self, db: Session):
        self.db = db
        self._acts: dict[uuid.UUID, dict[str, Any]] = {}
        self._codes: dict[tuple[type, uuid.UUID], str | None] = {}

    def code(self, model, oid: uuid.UUID | None) -> str | None:
        if oid is None:
            return None
        key = (model, oid)
        if key not in self._codes:
            self._codes[key] = self.db.scalar(select(model.code).where(model.id == oid))
        return self._codes[key]

    def activity(self, activity_id: uuid.UUID) -> dict[str, Any]:
        if activity_id not in self._acts:
            a = self.db.get(m.Activity, activity_id)
            pack = self.db.get(m.ChapterPack, a.pack_id)
            kcs = list(self.db.scalars(
                select(m.Competency.code).join(m.ActivityCompetency, m.ActivityCompetency.competency_id
                                               == m.Competency.id)
                .where(m.ActivityCompetency.activity_id == a.id)
                .order_by(m.ActivityCompetency.role, m.ActivityCompetency.order)))
            prereq = self.code(m.Prerequisite, a.prerequisite_id)
            self._acts[activity_id] = {"code": a.code, "title": a.title or a.code, "role": a.role,
                                       "pack": pack.code, "pack_version": pack.version,
                                       "kcs": kcs + ([prereq] if prereq else [])}
        return self._acts[activity_id]


def _envelope(s: Settings, *, sid: uuid.UUID, student_id: uuid.UUID, verb: str, verb_fr: str, act: dict[str, Any],
              course_code: str | None, session_code: str | None, at: datetime, attempt: str | None,
              result: dict[str, Any] | None, kcs: list[str]) -> dict[str, Any]:
    base = _base(s)
    pack_iri = f"{base}/activities/{act['pack']}"
    context_ext = {ext(s, "knowledge-components"): kcs, ext(s, "pack-version"): act["pack_version"]}
    if session_code:
        context_ext[ext(s, "session")] = session_code
    context: dict[str, Any] = {
        "platform": "NEORYS", "language": "fr-FR",
        "contextActivities": {
            "parent": [{"objectType": "Activity", "id": pack_iri,
                        "definition": {"type": "http://adlnet.gov/expapi/activities/module"}}],
            "grouping": ([{"objectType": "Activity", "id": f"{base}/courses/{course_code}",
                           "definition": {"type": "http://adlnet.gov/expapi/activities/course"}}]
                         if course_code else [])},
        "extensions": context_ext}
    if attempt:
        try:
            context["registration"] = str(uuid.UUID(attempt))
        except ValueError:
            pass
    st: dict[str, Any] = {
        "id": str(sid), "version": XAPI_VERSION,
        "actor": {"objectType": "Agent", "account": {"homePage": f"{base}/learners",
                                                      "name": pseudonym(student_id, s)}},
        "verb": {"id": verb, "display": {"fr-FR": verb_fr}},
        "object": {"objectType": "Activity", "id": f"{pack_iri}/{act['code']}",
                   "definition": {"type": "http://adlnet.gov/expapi/activities/" + (
                       "assessment" if act["role"] == "assessment" else "question"),
                       "name": {"fr-FR": act["title"]}}},
        "context": context, "timestamp": _iso(at)}
    if result is not None:
        st["result"] = result
    return st


def statement_for_event(db: Session, ev: m.LearningEvent, s: Settings | None = None,
                        lookup: _Lookup | None = None) -> dict[str, Any]:
    s = s or get_settings()
    lk = lookup or _Lookup(db)
    act = lk.activity(ev.activity_id)
    ana = db.scalar(select(m.ResponseAnalysis).where(m.ResponseAnalysis.event_id == ev.id)
                    .order_by(m.ResponseAnalysis.analyzed_at.desc()).limit(1))
    attempt = (ev.client_meta or {}).get("attempt_id")
    hint_level = 0
    if attempt:
        hint_level = max((lvl for lvl in db.scalars(select(m.HintRequest.level).where(
            m.HintRequest.student_id == ev.student_id, m.HintRequest.attempt_id == uuid.UUID(attempt)))),
                         default=0)
    rext: dict[str, Any] = {ext(s, "hint-level"): hint_level, ext(s, "input-mode"): ev.input_mode}
    result: dict[str, Any] = {"completion": True, "extensions": rext}
    if ana is not None:
        result["success"] = bool(ana.correct)
        rext[ext(s, "with-steps")] = bool(ana.with_steps)
        rext[ext(s, "engine")] = f"{ana.engine}@{ana.engine_version}"
        if ana.misconception_id:
            rext[ext(s, "misconception")] = lk.code(m.Misconception, ana.misconception_id)
    if s.xapi_include_responses:
        result["response"] = "\n".join(ev.steps or []) or (ev.final_answer or "")
    return _envelope(s, sid=statement_id("learning_event", ev.id), student_id=ev.student_id, verb=ANSWERED,
                     verb_fr="a répondu", act=act, course_code=lk.code(m.Course, ev.course_id),
                     session_code=lk.code(m.LearningSession, ev.session_id), at=ev.occurred_at, attempt=attempt,
                     result=result, kcs=act["kcs"])


def statement_for_hint(db: Session, h: m.HintRequest, s: Settings | None = None,
                       lookup: _Lookup | None = None) -> dict[str, Any]:
    s = s or get_settings()
    lk = lookup or _Lookup(db)
    act = lk.activity(h.activity_id)
    solution = h.level >= SOLUTION_LEVEL
    rext: dict[str, Any] = {ext(s, "hint-level"): h.level, ext(s, "hint-situation"): h.situation}
    if h.focus and not solution:
        rext[ext(s, "hint-focus")] = h.focus
    if h.misconception_id:
        rext[ext(s, "misconception")] = lk.code(m.Misconception, h.misconception_id)
    comp = lk.code(m.Competency, h.competency_id)
    return _envelope(s, sid=statement_id("hint_request", h.id), student_id=h.student_id,
                     verb=verb_iri(s, "viewed-solution" if solution else "requested-hint"),
                     verb_fr="a affiché la solution" if solution else "a demandé un indice", act=act,
                     course_code=lk.code(m.Course, h.course_id), session_code=lk.code(m.LearningSession, h.session_id),
                     at=h.occurred_at, attempt=str(h.attempt_id), result={"extensions": rext},
                     kcs=[comp] if comp else act["kcs"])


def statement_for_capsule(db: Session, r: m.CapsuleResult, s: Settings | None = None,
                          lookup: _Lookup | None = None) -> dict[str, Any]:
    """Capsule terminée. Les réponses détaillées du lecteur restent dans `capsule_result.payload`."""
    s = s or get_settings()
    lk = lookup or _Lookup(db)
    cap = db.get(m.Capsule, r.capsule_id)
    pack = db.get(m.ChapterPack, cap.pack_id)
    act = {"code": f"capsules/{cap.code}", "title": cap.title, "role": "capsule", "pack": pack.code,
           "pack_version": pack.version}
    st = _envelope(s, sid=statement_id("capsule_result", r.id), student_id=r.student_id, verb=COMPLETED,
                   verb_fr="a terminé", act=act, course_code=lk.code(m.Course, r.course_id), session_code=None,
                   at=r.created_at, attempt=None, kcs=[cap.target_code], result={
                       "completion": True, "success": r.decision == "valide",
                       "score": {"raw": r.score, "min": 0, "max": r.total,
                                 "scaled": round(r.score / r.total, 4) if r.total else 0},
                       "extensions": {ext(s, "capsule-decision"): r.decision,
                                      ext(s, "help-requested"): bool(r.help_requested),
                                      ext(s, "capsule-target"): cap.target_kind}})
    st["object"]["definition"]["type"] = "http://adlnet.gov/expapi/activities/lesson"
    return st


def _store(db: Session, source_type: str, source_id: uuid.UUID, student_id: uuid.UUID,
           st: dict[str, Any]) -> None:
    db.execute(insert(m.XapiStatement).values(
        id=uuid.UUID(st["id"]), source_type=source_type, source_id=source_id, student_id=student_id,
        actor=st["actor"]["account"]["name"], verb=st["verb"]["id"], object_id=st["object"]["id"],
        timestamp=datetime.fromisoformat(st["timestamp"].replace("Z", "+00:00")), statement=st)
        .on_conflict_do_nothing(constraint="uq_xapi_statement_source"))


def record_event(db: Session, ev: m.LearningEvent) -> None:
    """À appeler après le recalcul (l'analyse de la réponse fait partie de la déclaration)."""
    s = get_settings()
    if s.xapi_enabled:
        _store(db, "learning_event", ev.id, ev.student_id, statement_for_event(db, ev, s))


def record_hint(db: Session, h: m.HintRequest) -> None:
    s = get_settings()
    if s.xapi_enabled:
        _store(db, "hint_request", h.id, h.student_id, statement_for_hint(db, h, s))


def statement_for_exam(db: Session, a: m.ExamAttempt, s: Settings | None = None,
                       lookup: _Lookup | None = None) -> dict[str, Any]:
    """Copie d'annale rendue. Les réponses écrites ne sont pas recopiées (seulement juste, faux ou ouverte)."""
    s = s or get_settings()
    paper = db.get(m.ExamPaper, a.paper_id)
    qs = db.scalars(select(m.ExamQuestion).where(m.ExamQuestion.paper_id == paper.id)
                    .order_by(m.ExamQuestion.position)).all()
    answers = a.answers or {}
    detail = [{"question": q.number, "result": (answers.get(str(q.id)) or {}).get("result") or "unanswered",
               "help": int((answers.get(str(q.id)) or {}).get("help", 0))} for q in qs]
    base = _base(s)
    paper_iri = f"{base}/exams/{paper.country_pack}/{paper.exam}/{paper.id}"
    st: dict[str, Any] = {
        "id": str(statement_id("exam_attempt", a.id)), "version": XAPI_VERSION,
        "actor": {"objectType": "Agent", "account": {"homePage": f"{base}/learners",
                                                      "name": pseudonym(a.student_id, s)}},
        "verb": {"id": COMPLETED, "display": {"fr-FR": "a terminé"}},
        "object": {"objectType": "Activity", "id": paper_iri,
                   "definition": {"type": "http://adlnet.gov/expapi/activities/assessment",
                                  "name": {paper.locale or "fr": paper.title}}},
        "result": {"completion": True,
                   "score": {"raw": a.score or 0.0, "min": 0, "max": paper.points,
                             "scaled": round((a.score or 0.0) / paper.points, 4) if paper.points else 0},
                   "extensions": {ext(s, "exam-mode"): a.mode, ext(s, "exam-questions"): detail}},
        "context": {"platform": "NEORYS", "language": paper.locale or "fr",
                    "extensions": {ext(s, "exam"): f"{paper.exam} {paper.subject} {paper.year}"}},
        "timestamp": _iso(a.submitted_at or a.created_at)}
    return st


def record_exam(db: Session, a: m.ExamAttempt) -> None:
    """À appeler quand la copie vient d'être rendue (`submitted_at` posé)."""
    s = get_settings()
    if s.xapi_enabled and a.submitted_at is not None:
        _store(db, "exam_attempt", a.id, a.student_id, statement_for_exam(db, a, s))


def record_capsule(db: Session, r: m.CapsuleResult) -> None:
    s = get_settings()
    if s.xapi_enabled:
        _store(db, "capsule_result", r.id, r.student_id, statement_for_capsule(db, r, s))


def backfill(db: Session) -> dict[str, int]:
    """Déclarations des traces qui n'en ont pas encore (base existante, démo). Sans effet si tout est à jour."""
    s = get_settings()
    lk = _Lookup(db)
    done = {(t, i) for t, i in db.execute(select(m.XapiStatement.source_type, m.XapiStatement.source_id))}
    out = {"learning_event": 0, "hint_request": 0, "capsule_result": 0, "exam_attempt": 0}
    for ev in db.scalars(select(m.LearningEvent).order_by(m.LearningEvent.occurred_at)):
        if ("learning_event", ev.id) not in done:
            _store(db, "learning_event", ev.id, ev.student_id, statement_for_event(db, ev, s, lk))
            out["learning_event"] += 1
    for h in db.scalars(select(m.HintRequest).order_by(m.HintRequest.occurred_at)):
        if ("hint_request", h.id) not in done:
            _store(db, "hint_request", h.id, h.student_id, statement_for_hint(db, h, s, lk))
            out["hint_request"] += 1
    for r in db.scalars(select(m.CapsuleResult).order_by(m.CapsuleResult.created_at)):
        if ("capsule_result", r.id) not in done:
            _store(db, "capsule_result", r.id, r.student_id, statement_for_capsule(db, r, s, lk))
            out["capsule_result"] += 1
    for a in db.scalars(select(m.ExamAttempt).where(m.ExamAttempt.submitted_at.is_not(None))
                        .order_by(m.ExamAttempt.submitted_at)):
        if ("exam_attempt", a.id) not in done:
            _store(db, "exam_attempt", a.id, a.student_id, statement_for_exam(db, a, s))
            out["exam_attempt"] += 1
    return out


def statements(db: Session) -> Iterable[dict[str, Any]]:
    yield from db.scalars(select(m.XapiStatement.statement).order_by(m.XapiStatement.timestamp,
                                                                    m.XapiStatement.id))


def export_jsonl(db: Session, out: IO[str]) -> int:
    n = 0
    for st in statements(db):
        out.write(json.dumps(st, ensure_ascii=False) + "\n")
        n += 1
    return n


BKT_COLUMNS = ("order_id", "user_id", "skill_name", "correct", "hint_level", "solution_shown", "timestamp",
               "activity")


def export_bkt(db: Session, out: IO[str]) -> int:
    """Une ligne par (réponse, compétence), dans l'ordre chronologique : le format d'entrée de pyBKT
    (`order_id`, `user_id`, `skill_name`, `correct`). Calculé uniquement à partir des déclarations xAPI, ce qui
    prouve qu'elles suffisent. Une réponse obtenue après la solution affichée compte comme un échec."""
    s = get_settings()
    w = csv.writer(out)
    w.writerow(BKT_COLUMNS)
    n = 0
    for st in statements(db):
        if st["verb"]["id"] != ANSWERED or "success" not in st.get("result", {}):
            continue
        level = st["result"]["extensions"].get(ext(s, "hint-level"), 0)
        shown = level >= SOLUTION_LEVEL
        for kc in st["context"]["extensions"].get(ext(s, "knowledge-components"), []):
            n += 1
            w.writerow((n, st["actor"]["account"]["name"], kc, int(st["result"]["success"] and not shown), level,
                        int(shown), st["timestamp"], st["object"]["id"].rsplit("/", 1)[-1]))
    return n


def push(db: Session, client: httpx.Client | None = None, batch: int = 100) -> int:
    """Envoie au LRS externe (XAPI_LRS_URL) les déclarations pas encore envoyées. À lancer par cron, jamais
    pendant une requête d'élève : un LRS lent ou absent ne doit pas ralentir le tuteur."""
    s = get_settings()
    if not s.xapi_lrs_url:
        raise RuntimeError("XAPI_LRS_URL n'est pas configurée")
    c = client or httpx.Client(timeout=30.0)
    url = s.xapi_lrs_url.rstrip("/") + "/statements"
    auth = (s.xapi_lrs_username, s.xapi_lrs_password) if s.xapi_lrs_username else None
    sent = 0
    while True:
        rows = list(db.scalars(select(m.XapiStatement).where(m.XapiStatement.forwarded_at.is_(None))
                               .order_by(m.XapiStatement.timestamp).limit(batch)))
        if not rows:
            return sent
        r = c.post(url, json=[r.statement for r in rows], auth=auth,
                   headers={"X-Experience-API-Version": XAPI_VERSION})
        if r.status_code not in (200, 204, 409):  # 409 : déjà reçues (identifiants déterministes)
            raise RuntimeError(f"LRS : HTTP {r.status_code} {r.text[:200]}")
        now = datetime.now(UTC)
        for row in rows:
            row.forwarded_at = now
        db.commit()
        sent += len(rows)


def forget(db: Session, user_id: uuid.UUID) -> int:
    """Droit à l'effacement : supprime les déclarations d'un élève (celles déjà envoyées à un LRS externe
    doivent y être effacées aussi, par son propre outil, avec le pseudonyme affiché)."""
    return db.execute(delete(m.XapiStatement).where(m.XapiStatement.student_id == user_id)).rowcount
