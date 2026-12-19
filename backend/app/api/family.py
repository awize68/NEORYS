"""Espace parent (lot VC1) : enfants, consentement, notes et avancement des parcours de révision."""
from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.db import get_db
from app.services import guardians as gd

router = APIRouter(prefix="/api/parent", tags=["espace parent"])


def parent_user(user: m.User = Depends(current_user)) -> m.User:
    if user.role != "parent":
        raise HTTPException(403, "Espace réservé aux parents")
    return user


def _run(db: Session, fn, *a, **kw):  # noqa: ANN001
    try:
        out = fn(*a, **kw)
    except gd.GuardianError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return out


@router.get("/children")
def children(db: Session = Depends(get_db), user: m.User = Depends(parent_user)):
    return {"children": gd.children(db, user)}


@router.post("/children/{student_id}/consent")
def consent(student_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(parent_user)):
    """Charte acceptée et consentement donné pour cet enfant : ses informations deviennent visibles."""
    _run(db, gd.give_consent, db, user, student_id)
    return {"ok": True}


@router.get("/children/{student_id}")
def child(student_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(parent_user)):
    return _run(db, gd.child_overview, db, user, student_id)


def _child_report(db: Session, parent: m.User, student_id: uuid.UUID) -> dict:
    from app.services import releve

    g, s = gd.link_for(db, parent, student_id)
    if g.consent_at is None or not g.receives_grades:
        raise gd.GuardianError("Relevé non disponible : l'accord de suivi n'est pas encore donné.", 403)
    out = releve.report(db, s, for_parent=True)
    return {"display_name": s.display_name, "groups": gd.guardian_groups(db, s), **out}


@router.get("/children/{student_id}/report")
def child_report(student_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(parent_user)):
    """Relevé de notes de l'enfant, par matière, avec l'avancement des révisions des notes sous le seuil."""
    return _run(db, _child_report, db, user, student_id)


# --------------------------------------------------------------------------- « Comprendre » (IA explicative)
class ExplainIn(BaseModel):
    topic: str
    question: str | None = Field(None, max_length=500)
    grade_id: str | None = None


_ASKED: dict[uuid.UUID, list[float]] = {}
QUESTIONS_PER_HOUR = 30


def _rate(user: m.User) -> None:
    """Questions libres : 30 par heure et par parent (l'IA coûte et ne doit pas servir à autre chose)."""
    now = time.monotonic()
    recent = [t for t in _ASKED.get(user.id, []) if now - t < 3600]
    if len(recent) >= QUESTIONS_PER_HOUR:
        raise HTTPException(429, "Trop de questions pour l'instant : réessayez dans une heure.")
    _ASKED[user.id] = [*recent, now]


def _explain_run(db: Session, fn, *a, **kw):  # noqa: ANN001
    from app.services import parent_explain as pe

    try:
        out = fn(*a, **kw)
    except (pe.ExplainError, gd.GuardianError) as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return out


@router.get("/children/{student_id}/explain")
def explain_menu(student_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(parent_user)):
    """Questions toutes faites et notes que l'on peut expliquer une à une."""
    from app.services import parent_explain as pe

    return _explain_run(db, pe.questions, db, user, student_id)


@router.post("/children/{student_id}/explain")
def explain(student_id: uuid.UUID, body: ExplainIn, db: Session = Depends(get_db),
            user: m.User = Depends(parent_user)):
    """Explique au parent, dans sa langue, les notes, les compétences et l'accompagnement de son enfant."""
    from app.services import parent_explain as pe

    if body.topic == "question":
        _rate(user)
    return _explain_run(db, pe.explain, db, user, student_id, body.topic, question=body.question,
                        grade_id=body.grade_id)
