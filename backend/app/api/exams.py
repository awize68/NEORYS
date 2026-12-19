"""« Préparer le Brevet / le Bac » (lot S10, docs/20-annales.md).

Responsables (rôle `admin`) : catalogue des examens et des sources du pack pays, import d'un sujet officiel
(fichier ou lien d'une source déclarée), préparation par le LLM, relecture question par question, licence,
publication. Élèves : la bibliothèque n'apparaît qu'aux niveaux d'examen (3e, 1re, Tle en France) et elle est
la même pour tous les élèves du niveau dans le pays, quels que soient leur classe ou leur prof.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.ai.embeddings import get_embedder
from app.auth.deps import current_user, require_roles
from app.config import get_settings
from app.db import get_db, session_factory
from app.i18n.catalog import CATALOG
from app.i18n.messages import tr, ui_locale
from app.llm.provider import LlmService, get_provider
from app.services import exams as xs
from app.services import xapi

router = APIRouter(prefix="/api/exams", tags=["annales"])
staff = require_roles("admin")  # le Responsable gère la bibliothèque de son établissement
student = require_roles("student")


def _fail(exc: xs.ExamError) -> HTTPException:
    detail = str(exc) if ui_locale() == "fr" or exc.code not in CATALOG else tr(exc.code)
    return HTTPException(exc.status, detail)


def _embedder():
    try:
        return get_embedder()
    except LookupError:
        return None


def _staff_pack(db: Session, user: m.User, pack: str | None) -> str:
    """Pack de l'établissement ; un administrateur de plateforme (sans établissement) peut en choisir un."""
    own = xs.pack_code_of(db, user)
    if pack and user.role == "admin" and user.institution_id is None:
        return pack.lower()
    return own


def _paper(db: Session, user: m.User, paper_id: str) -> m.ExamPaper:
    try:
        p = db.get(m.ExamPaper, uuid.UUID(paper_id))
    except ValueError:
        p = None
    if p is None or (user.institution_id is not None and p.country_pack != xs.pack_code_of(db, user)):
        raise HTTPException(404, "Sujet introuvable")
    return p


def _question_staff(q: m.ExamQuestion) -> dict[str, Any]:
    return {"id": str(q.id), "position": q.position, "number": q.number, "exercise": q.exercise,
            "statement": q.statement, "points": q.points, "answer_kind": q.answer_kind, "expected": q.expected,
            **{k: (q.prep or {}).get(k, [] if k != "method" else "") for k in xs.PREP_KEYS},
            "source_blocks": (q.prep or {}).get("source_blocks", []), "figure": (q.prep or {}).get("figure"),
            "validated": q.validated_by is not None}


def _paper_staff(db: Session, p: m.ExamPaper, full: bool = False) -> dict[str, Any]:
    pack = xs.pack_of(p.country_pack)
    qs = xs.questions_of(db, p)
    out = dict(xs.paper_summary(pack, p), source=p.source_code, source_url=p.source_url, licence=p.licence,
               licence_checked=p.licence_checked_by is not None, error=p.error_message, filename=p.filename,
               questions_total=len(qs), questions_validated=sum(q.validated_by is not None for q in qs),
               published_at=p.published_at.isoformat() if p.published_at else None)
    if full:
        out["questions"] = [_question_staff(q) for q in qs]
        out["blocks"] = p.blocks
    return out


# --------------------------------------------------------------------------- enseignants et administrateurs
@router.get("/catalog")
def exam_catalog(pack: str | None = None, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    try:
        return xs.catalog(xs.pack_of(_staff_pack(db, user, pack)))
    except xs.ExamError as exc:
        raise _fail(exc) from exc


@router.get("/papers")
def list_papers(pack: str | None = None, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    code = _staff_pack(db, user, pack)
    rows = db.scalars(select(m.ExamPaper).where(m.ExamPaper.country_pack == code)
                      .order_by(m.ExamPaper.year.desc(), m.ExamPaper.created_at.desc()))
    return [_paper_staff(db, p) for p in rows]


def _import(db: Session, user: m.User, pack: str | None, filename: str, data: bytes, **kw) -> dict[str, Any]:
    try:
        p = xs.import_paper(db, user, xs.pack_of(_staff_pack(db, user, pack)), filename=filename, data=data, **kw)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return _paper_staff(db, p)


@router.post("/papers", status_code=201)
async def upload_paper(file: UploadFile = File(...), exam: str = Form(...), subject: str = Form(...),
                       year: int = Form(..., ge=1990, le=2100), source: str = Form(...),
                       session: str | None = Form(None), source_url: str | None = Form(None),
                       locale: str | None = Form(None), pack: str | None = Form(None),
                       db: Session = Depends(get_db), user: m.User = Depends(staff)):
    data = await file.read(xs.MAX_FILE + 1)
    return _import(db, user, pack, file.filename or "sujet.pdf", data, exam=exam, subject=subject, year=year,
                   source=source, session=session or None, source_url=source_url or None, locale=locale or None)


class FromUrl(BaseModel):
    url: str
    exam: str
    subject: str
    year: int = Field(ge=1990, le=2100)
    source: str
    session: str | None = None
    locale: str | None = None
    pack: str | None = None


@router.post("/papers/from-url", status_code=201)
def paper_from_url(body: FromUrl, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    """Télécharge le sujet sur le site officiel d'une source du pack (aucun autre domaine n'est accepté)."""
    try:
        src = xs.source_of(xs.pack_of(_staff_pack(db, user, body.pack)), body.source)
        name, data = xs.fetch(src, body.url)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    return _import(db, user, body.pack, name, data, exam=body.exam, subject=body.subject, year=body.year,
                   source=body.source, session=body.session, source_url=body.url, locale=body.locale)


@router.get("/papers/{paper_id}")
def get_paper(paper_id: str, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    return _paper_staff(db, _paper(db, user, paper_id), full=True)


@router.get("/papers/{paper_id}/file")
def paper_file(paper_id: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    if user.role == "student":
        try:
            p = xs.visible_paper(db, user, paper_id)
        except xs.ExamError as exc:
            raise _fail(exc) from exc
    else:
        p = _paper(db, user, paper_id)
    return Response(p.content, media_type=p.mime_type,
                    headers={"Content-Disposition": f'inline; filename="{p.filename}"'})


def exam_llm() -> tuple[str, str | None]:
    s = get_settings()
    return (s.exam_llm_provider or s.llm_provider), (s.exam_llm_model or None)


def _prepare_job(paper_id: uuid.UUID) -> None:
    with session_factory()() as db:
        p = db.get(m.ExamPaper, paper_id)
        name, model = exam_llm()
        try:
            svc = LlmService(get_provider(name, model=model), db)
        except Exception as exc:  # noqa: BLE001  fournisseur mal configuré
            p.status, p.error_message = "failed", f"Fournisseur d'IA indisponible : {exc}"
            db.commit()
            return
        xs.run_prepare(db, p, svc, _embedder())
        db.commit()


@router.post("/papers/{paper_id}/prepare", status_code=202)
def prepare_paper(paper_id: str, background: BackgroundTasks, db: Session = Depends(get_db),
                  user: m.User = Depends(staff)):
    p = _paper(db, user, paper_id)
    if p.status == "preparing":
        raise HTTPException(409, "Préparation déjà en cours")
    if p.status == "published":
        raise HTTPException(409, "Sujet publié : retire-le d'abord de la bibliothèque pour le préparer à nouveau")
    name, model = exam_llm()
    try:
        xs.check_ai_allowed(xs.pack_of(p.country_pack), get_provider(name, model=model))
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"Fournisseur d'IA indisponible : {exc}") from exc
    p.status, p.error_message = "preparing", None
    db.commit()
    background.add_task(_prepare_job, p.id)
    return _paper_staff(db, p)


class QuestionEdit(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    number: str | None = None
    exercise: str | None = None
    statement: str | None = None
    points: float | None = None
    answer_kind: Literal["value", "expression", "open"] | None = None
    expected: str | None = None
    method: str | None = None
    hints: list[str] | None = None
    solution: list[str] | None = None
    mistakes: list[dict[str, str]] | None = None
    tips: list[str] | None = None
    skills: list[str] | None = None
    criteria: list[str] | None = None
    figure: dict[str, Any] | None = None
    validate_: bool = Field(False, alias="validate")


@router.patch("/papers/{paper_id}/questions/{question_id}")
def edit_question(paper_id: str, question_id: str, body: QuestionEdit, db: Session = Depends(get_db),
                  user: m.User = Depends(staff)):
    p = _paper(db, user, paper_id)
    if p.status == "published":
        raise HTTPException(409, "Sujet publié : retire-le d'abord de la bibliothèque pour le modifier")
    try:
        q = db.get(m.ExamQuestion, uuid.UUID(question_id))
    except ValueError:
        q = None
    if q is None or q.paper_id != p.id:
        raise HTTPException(404, "Question introuvable")
    data = body.model_dump(exclude_unset=True, exclude={"validate_"})
    try:
        if data:
            xs.update_question(q, data)
        if body.validate_:
            xs.validate_question(q, user)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return _question_staff(q)


class PaperEdit(BaseModel):
    licence_checked: bool | None = None
    title: str | None = Field(None, min_length=3, max_length=300)
    action: Literal["publish", "unpublish"] | None = None


@router.patch("/papers/{paper_id}")
def edit_paper(paper_id: str, body: PaperEdit, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    p = _paper(db, user, paper_id)
    if body.title:
        p.title = body.title
    if body.licence_checked is not None:
        p.licence_checked_by = user.id if body.licence_checked else None
    try:
        if body.action == "publish":
            xs.publish(db, p, user, _embedder())
        elif body.action == "unpublish" and p.status == "published":
            p.status = "archived"
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return _paper_staff(db, p, full=True)


@router.delete("/papers/{paper_id}", status_code=204)
def delete_paper(paper_id: str, db: Session = Depends(get_db), user: m.User = Depends(staff)):
    p = _paper(db, user, paper_id)
    if p.status == "published":
        raise HTTPException(409, "Sujet publié : retire-le d'abord de la bibliothèque")
    db.delete(p)
    db.commit()


# --------------------------------------------------------------------------- élèves
@router.get("/me")
def my_exams(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Examens de l'élève (pour afficher ou non l'entrée du menu). Vide hors niveau d'examen."""
    if user.role != "student":
        return {"exams": []}
    try:
        _, exams = xs.exams_for_student(db, user)
    except xs.ExamError:
        return {"exams": []}
    return {"exams": [{"code": e.code, "label": e.label, "level": e.level} for e in exams]}


@router.get("/library")
def exam_library(db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        return xs.library(db, user)
    except xs.ExamError as exc:
        raise _fail(exc) from exc


def _question_student(q: m.ExamQuestion, entry: dict[str, Any] | None, reveal: bool) -> dict[str, Any]:
    out = {"id": str(q.id), "number": q.number, "exercise": q.exercise, "statement": q.statement,
           "points": q.points, "answer_kind": q.answer_kind, "skills": (q.prep or {}).get("skills", []),
           "help_total": len(xs.help_rungs(q)), "work": entry or {},
           "figure": (xs.figure_views((q.prep or {}).get("figure")) or {}).get("given")}
    if reveal:
        out["correction"] = {"expected": q.expected, "solution": (q.prep or {}).get("solution", []),
                             "criteria": (q.prep or {}).get("criteria", []), "tips": (q.prep or {}).get("tips", []),
                             "method": (q.prep or {}).get("method", ""),
                             "figure": (xs.figure_views((q.prep or {}).get("figure")) or {}).get("solution")}
    return out


def _attempt_out(db: Session, a: m.ExamAttempt, p: m.ExamPaper) -> dict[str, Any]:
    pack = xs.pack_of(p.country_pack)
    qs = xs.questions_of(db, p)
    reveal = a.mode == "practice" or a.submitted_at is not None
    work = a.answers or {}
    if a.mode == "mock" and a.submitted_at is None:  # rien n'est dit pendant l'examen blanc
        work = {k: {"answer": v.get("answer")} for k, v in work.items()}
    questions = []
    for q in qs:
        entry = work.get(str(q.id))
        show = a.submitted_at is not None or (a.mode == "practice" and int((entry or {}).get("help", 0)) >=
                                              len(xs.help_rungs(q)))
        questions.append(_question_student(q, entry, reveal and show))
    return {"attempt": dict(xs.attempt_summary(a), score_on_scale=xs.on_scale(pack, p, a.score),
                            scale_max=pack.grading.max),
            "paper": dict(xs.paper_summary(pack, p), has_file=True), "questions": questions}


class StartIn(BaseModel):
    mode: Literal["practice", "mock"] = "practice"


@router.post("/library/{paper_id}/attempts", status_code=201)
def start_attempt(paper_id: str, body: StartIn, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        p = xs.visible_paper(db, user, paper_id)
        a = xs.start(db, p, user, body.mode)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return _attempt_out(db, a, p)


def _attempt(db: Session, user: m.User, attempt_id: str) -> tuple[m.ExamAttempt, m.ExamPaper]:
    a = xs.attempt_of(db, user, attempt_id)
    return a, db.get(m.ExamPaper, a.paper_id)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        a, p = _attempt(db, user, attempt_id)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    return _attempt_out(db, a, p)


class AnswerIn(BaseModel):
    answer: str = Field(max_length=4000)


@router.post("/attempts/{attempt_id}/questions/{question_id}/answer")
def answer_question(attempt_id: str, question_id: str, body: AnswerIn, db: Session = Depends(get_db),
                    user: m.User = Depends(student)):
    try:
        a, _ = _attempt(db, user, attempt_id)
        out = xs.answer(a, xs.question_of(db, a, question_id), body.answer)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return out


@router.post("/attempts/{attempt_id}/questions/{question_id}/help")
def question_help(attempt_id: str, question_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        a, _ = _attempt(db, user, attempt_id)
        q = xs.question_of(db, a, question_id)
        out = xs.help_next(a, q)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    if out["rung"]["kind"] != "method" and (emb := _embedder()) is not None:
        out["similar"] = xs.similar(db, q, emb)
    return out


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        a, p = _attempt(db, user, attempt_id)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    xs.submit(a, xs.questions_of(db, p))
    db.flush()
    xapi.record_exam(db, a)
    db.commit()
    return _attempt_out(db, a, p)


class SelfIn(BaseModel):
    points: float = Field(ge=0)


@router.post("/attempts/{attempt_id}/questions/{question_id}/self")
def self_assess(attempt_id: str, question_id: str, body: SelfIn, db: Session = Depends(get_db),
                user: m.User = Depends(student)):
    try:
        a, p = _attempt(db, user, attempt_id)
        qs = xs.questions_of(db, p)
        xs.self_assess(a, xs.question_of(db, a, question_id), body.points, qs)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
    db.commit()
    return _attempt_out(db, a, p)


@router.get("/library/{paper_id}/similar")
def paper_check(paper_id: str, question: str = Query(...), db: Session = Depends(get_db),
                user: m.User = Depends(student)):
    """Questions semblables d'autres annales (RAG local), pour s'entraîner sur la même méthode."""
    try:
        p = xs.visible_paper(db, user, paper_id)
        q = db.get(m.ExamQuestion, uuid.UUID(question))
    except (xs.ExamError, ValueError) as exc:
        raise HTTPException(404, "Question introuvable") from exc
    if q is None or q.paper_id != p.id or (emb := _embedder()) is None:
        return []
    return xs.similar(db, q, emb)


# --------------------------------------------------------------------------- hors connexion
@router.get("/offline")
def exams_offline(db: Session = Depends(get_db), user: m.User = Depends(student)):
    """Annales à garder sur le téléphone (entraînement et examen blanc sans réseau)."""
    try:
        return xs.offline_bundle(db, user)
    except xs.ExamError as exc:
        raise _fail(exc) from exc


class OfflineWork(BaseModel):
    answer: str | None = Field(None, max_length=4000)
    help: int = Field(0, ge=0, le=20)
    self_points: float | None = Field(None, ge=0)


class OfflineAttempt(BaseModel):
    id: uuid.UUID = Field(description="Identifiant créé sur le téléphone : un renvoi ne crée pas de doublon")
    paper: uuid.UUID
    mode: Literal["practice", "mock"]
    deadline: datetime | None = None
    submitted_at: datetime | None = None
    answers: dict[str, OfflineWork] = Field(default_factory=dict)


class OfflineSync(BaseModel):
    attempts: list[OfflineAttempt] = Field(default_factory=list, max_length=50)


@router.post("/offline/sync")
def exams_sync(body: OfflineSync, db: Session = Depends(get_db), user: m.User = Depends(student)):
    out = [xs.sync_attempt(db, user, a.model_dump()) for a in body.attempts]
    db.commit()
    return {"attempts": out}


# --------------------------------------------------------------------------- enseignant : résultats de la classe
@router.get("/classes/{course_code}/results")
def class_results(course_code: str, db: Session = Depends(get_db),
                  user: m.User = Depends(require_roles("teacher", "admin"))):
    """Examens blancs des élèves de la classe (niveau d'examen seulement) et questions les moins réussies."""
    from app.api.common import get_course
    from app.auth.deps import can_access_course

    course = get_course(db, course_code)
    if not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    try:
        return xs.class_results(db, course)
    except xs.ExamError as exc:
        raise _fail(exc) from exc
