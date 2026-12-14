"""Module 5 — Tuteur : vérification ligne par ligne et échelle d'indices progressifs.

  - POST /api/tutor/check                 : vérification d'une réponse en cours, sûre pour l'élève ;
  - POST /api/tutor/hints                 : l'élève demande un indice (trace enregistrée) ;
  - POST /api/tutor/hints/{id}/rephrase   : reformulation par le LLM, à la demande (optionnelle) ;
  - POST /api/tutor/hints/preview         : l'enseignant essaie l'échelle sans rien enregistrer.

L'indice est TOUJOURS choisi par des règles (app/core/hints.py) ; le LLM ne fait que reformuler.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import get_embedder
from app.ai.retrieval import Retriever, sources_for
from app.api.common import course_pack_row, load_pack_cached, pick_session, sessions_of
from app.api.students import _resolve
from app.auth.deps import current_user, require_roles
from app.config import get_settings
from app.core.hints import REPHRASABLE_LEVELS, line_check, next_hint
from app.db import get_db
from app.domain_engines import Response, get_engine
from app.llm.provider import LlmService, get_provider
from app.packs.schema import Activity, Pack
from app.services.rephrasing import rephrase_hint_request

router = APIRouter(prefix="/api/tutor", tags=["tuteur"])


class WorkIn(BaseModel):
    """Réponse en cours de rédaction (rien n'est enregistré comme réponse)."""

    activity: str
    steps: list[str] | None = None
    final_answer: str | None = None
    number_line: dict[str, Any] | None = None
    context_answer: int | None = None
    pack: str | None = Field(None, description="Pack (enseignant ; l'élève utilise celui de son cours)")
    course: str | None = None

    def response(self) -> Response:
        nl = self.number_line if self.number_line and str(self.number_line.get("bound", "")).strip() else None
        return Response(steps=[s for s in (self.steps or []) if s.strip()], final_answer=self.final_answer,
                        number_line=nl, context_answer=self.context_answer)


class HintIn(WorkIn):
    attempt_id: uuid.UUID = Field(description="Identifiant de l'essai, généré par l'interface ; repris à l'envoi")
    session: str | None = None


class PreviewHintIn(WorkIn):
    previous: dict[str, int] = Field(default_factory=dict, description="Niveau déjà atteint par échelle")


def _pack_for(db: Session, user: m.User, body: WorkIn) -> tuple[Pack, m.ChapterPack, m.Course | None]:
    if user.role == "student":
        _, crs = _resolve(db, user, "me", body.course)
        pack_row = course_pack_row(db, crs)
        return load_pack_cached(db, pack_row), pack_row, crs
    code = body.pack or get_settings().default_pack
    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
    if pack_row is None:
        raise HTTPException(404, f"Pack inconnu : {code}")
    return load_pack_cached(db, pack_row), pack_row, None


def _activity(pack: Pack, code: str) -> Activity:
    try:
        return pack.activity_or_item(code)
    except KeyError as exc:
        raise HTTPException(404, f"Activité inconnue : {code}") from exc


@router.post("/check")
def check(body: WorkIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Chaque ligne garde-t-elle les solutions ? (sans la solution attendue ni le nom de l'erreur)"""
    pack, _, _ = _pack_for(db, user, body)
    act = _activity(pack, body.activity)
    return line_check(get_engine(pack.manifest.domain_engine.id), act, body.response(), pack)


@router.post("/hints/preview")
def preview_hint(body: PreviewHintIn, db: Session = Depends(get_db),
                 user: m.User = Depends(require_roles("teacher", "admin"))):
    """L'enseignant parcourt l'échelle d'indices d'une réponse, sans rien enregistrer."""
    pack, pack_row, _ = _pack_for(db, user, body)
    act = _activity(pack, body.activity)
    hint = next_hint(pack, get_engine(pack.manifest.domain_engine.id), act, body.response(), body.previous)
    _attach_sources(db, pack, pack_row, None, act, hint)
    return hint.as_dict()


def _attach_sources(db: Session, pack: Pack, pack_row: m.ChapterPack, course: m.Course | None, act: Activity,
                    hint) -> None:
    """« Voir le cours » : passages du cours validé qui traitent la difficulté visée par l'indice (RAG,
    app/ai/retrieval.py). Aucun appel au LLM ; un passage qui contient l'exercice même est écarté."""
    if not hint.counts:
        return
    retriever = Retriever(db, pack, pack_row, course, get_embedder())
    sources = sources_for(retriever, act, hint.misconception, hint.competency)
    if sources:
        hint.details["sources"] = sources


def _attempt_hints(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID) -> list[m.HintRequest]:
    return list(db.scalars(select(m.HintRequest).where(m.HintRequest.student_id == student_id,
                                                       m.HintRequest.attempt_id == attempt_id)
                           .order_by(m.HintRequest.occurred_at)))


def attempt_summary(pack: Pack, hints: list[m.HintRequest]) -> dict[str, Any]:
    level = max((h.level for h in hints), default=0)
    return {"count": len(hints), "max_level": level, "factor": pack.policy.hint_factor(level),
            "assisted": pack.policy.assisted(level)}


@router.post("/hints", status_code=201)
def request_hint(body: HintIn, db: Session = Depends(get_db), user: m.User = Depends(require_roles("student"))):
    """L'élève demande un indice. Chaque indice (niveaux 1 à 4) est une trace qui pèse sur la maîtrise."""
    return give_hint(db, user, body)


def give_hint(db: Session, user: m.User, body: HintIn, agent: dict | None = None) -> dict:
    """Indice suivant de l'échelle, enregistré comme trace (aussi utilisé par l'orchestrateur, `agent` = sa trace)."""
    student, crs = _resolve(db, user, "me", body.course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    act = _activity(pack, body.activity)
    engine = get_engine(pack.manifest.domain_engine.id)
    previous_rows = _attempt_hints(db, student.id, body.attempt_id)
    if any(h.course_id != crs.id for h in previous_rows):
        raise HTTPException(409, "Cet essai appartient à un autre cours")
    previous: dict[str, int] = {}
    for h in previous_rows:
        previous[h.focus] = max(previous.get(h.focus, 0), h.level)
    resp = body.response()
    hint = next_hint(pack, engine, act, resp, previous)
    _attach_sources(db, pack, pack_row, crs, act, hint)
    out = hint.as_dict() | {"id": None}
    if hint.counts:
        sess, _ = pick_session(sessions_of(db, crs), body.session)
        act_row = db.scalar(select(m.Activity).where(m.Activity.pack_id == pack_row.id, m.Activity.code == act.id))

        def obj_id(model, code):
            if not code:
                return None
            return db.scalar(select(model.id).where(model.pack_id == pack_row.id, model.code == code))

        row = m.HintRequest(
            student_id=student.id, course_id=crs.id, session_id=sess.id if sess else None, activity_id=act_row.id,
            attempt_id=body.attempt_id, occurred_at=datetime.now(UTC), steps=resp.steps or None,
            situation=hint.situation, level=hint.level, focus=hint.focus or "", ladder_id=obj_id(m.HintLadder,
                                                                                                hint.ladder),
            misconception_id=obj_id(m.Misconception, hint.misconception),
            competency_id=obj_id(m.Competency, hint.competency), line=hint.line, text=hint.text,
            details=(hint.details | ({"agent": agent} if agent else {})) or None)
        db.add(row)
        db.flush()
        db.add(m.AuditLog(actor=f"user:{user.username}", action="hint_request.create", object_type="hint_request",
                          object_id=row.id, details={"activity": act.id, "level": hint.level}))
        db.commit()
        previous_rows.append(row)
        out["id"] = str(row.id)
    if "method" in out["details"]:
        out["details"]["method"] |= {"pack": pack_row.code, "course": crs.code}
    out["attempt"] = attempt_summary(pack, previous_rows)
    return out


@router.post("/hints/{hint_id}/rephrase")
def rephrase_hint(hint_id: uuid.UUID, course: str | None = Query(None), db: Session = Depends(get_db),
                  user: m.User = Depends(require_roles("student"))):
    """« Je ne comprends pas » : reformulation validée par l'enseignant si elle existe (instantané), sinon LLM
    en direct appuyé sur le cours, sous garde-fous (app/services/rephrasing.py). Le texte du pack reste la
    référence : une reformulation refusée laisse à l'élève le texte d'origine."""
    student, _ = _resolve(db, user, "me", course)
    row = db.get(m.HintRequest, hint_id)
    if row is None or row.student_id != student.id:
        raise HTTPException(404, "Indice inconnu")
    if row.level not in REPHRASABLE_LEVELS:
        raise HTTPException(409, "Cet indice ne se reformule pas (exemple résolu)")
    act = db.get(m.Activity, row.activity_id)
    pack = load_pack_cached(db, db.get(m.ChapterPack, act.pack_id))
    out = rephrase_hint_request(db, row, pack, act.code,
                                lambda: LlmService(get_provider(get_settings().llm_provider), db))
    db.commit()
    return out


# --------------------------------------------------------------------------- orchestrateur (question libre)
class AskIn(HintIn):
    message: str | None = Field(None, max_length=500, description="Question libre de l'élève (non conservée)")


@router.post("/ask")
def ask(body: AskIn, db: Session = Depends(get_db), user: m.User = Depends(require_roles("student"))):
    """L'élève pose une question libre sur son exercice. L'orchestrateur borné (app/agent/orchestrator.py)
    reconnaît l'intention et suit un plan fixé : indice, vérification, passage du cours ou exercice suivant.
    Aucun appel au LLM génératif. Le texte de la question n'est pas enregistré, seulement l'intention."""
    from app.agent.orchestrator import Tools, TutorAgent
    from app.api.students import next_activity

    student, crs = _resolve(db, user, "me", body.course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    act = _activity(pack, body.activity)
    embedder = get_embedder()
    tools = Tools(
        hint=lambda trace: give_hint(db, user, body, agent=trace),
        check=lambda: line_check(get_engine(pack.manifest.domain_engine.id), act, body.response(), pack),
        next=lambda: next_activity("me", crs.code, db, user),
        retriever=Retriever(db, pack, pack_row, crs, embedder))
    reply = TutorAgent(pack, act, embedder, tools).handle(body.message)
    db.add(m.AuditLog(actor=f"user:{user.username}", action="tutor.ask", object_type="activity", object_id=None,
                      details={"activity": act.id, "intent": reply.intent, "method": reply.method,
                               "trace": [{"tool": t.tool, "summary": t.summary, "ms": t.ms} for t in reply.trace]}))
    db.commit()
    return reply.as_dict(with_trace=False)


class AskPreviewIn(AskIn):
    attempt_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    previous: dict[str, int] = Field(default_factory=dict)


@router.post("/ask/preview")
def ask_preview(body: AskPreviewIn, db: Session = Depends(get_db),
                user: m.User = Depends(require_roles("teacher", "admin"))):
    """L'enseignant essaie l'orchestrateur et voit sa trace (outils appelés, durées), sans rien enregistrer."""
    from app.agent.orchestrator import Tools, TutorAgent
    from app.core.recommender import next_step

    pack, pack_row, _ = _pack_for(db, user, body)
    act = _activity(pack, body.activity)
    engine = get_engine(pack.manifest.domain_engine.id)
    embedder = get_embedder()

    def hint(trace):
        h = next_hint(pack, engine, act, body.response(), body.previous)
        _attach_sources(db, pack, pack_row, None, act, h)
        return h.as_dict()

    def nxt():
        s = next_step(pack, {}, {act.id})
        return {"kind": s.kind, "activity": s.activity, "title": pack.activities[s.activity].title
                if s.activity else None, "why": s.student_message, "rationale": s.rationale}

    tools = Tools(hint=hint, check=lambda: line_check(engine, act, body.response(), pack), next=nxt,
                  retriever=Retriever(db, pack, pack_row, None, embedder))
    return TutorAgent(pack, act, embedder, tools).handle(body.message).as_dict(with_trace=True)
