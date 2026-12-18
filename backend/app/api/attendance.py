"""Absences et retards (espace Vie de classe) : appel, justification par les parents, décision de la vie scolaire."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.db import get_db
from app.services import attendance as att

router = APIRouter(prefix="/api/attendance", tags=["absences et retards"])


def _run(db: Session, fn, *a, **kw):  # noqa: ANN001
    try:
        out = fn(*a, **kw)
    except att.AttendanceError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return out


def _role(user: m.User, *roles: str) -> m.User:
    if user.role not in roles:
        raise HTTPException(403, "Accès refusé")
    return user


# --------------------------------------------------------------------------- appel (professeur, vie scolaire)
class Entry(BaseModel):
    student_id: str
    status: str = "present"
    late_minutes: int | None = None


class CallIn(BaseModel):
    day: date
    slot: str = Field(..., max_length=5)
    entries: list[Entry] = Field(default_factory=list, max_length=200)


@router.get("/courses")
def call_courses(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "teacher", "admin")
    return {"courses": _run(db, att.call_courses, db, user), "today": att.today(db, user.institution_id)}


@router.get("/courses/{course_code}")
def get_call(course_code: str, day: date = Query(...), slot: str = Query(..., max_length=5),
             db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "teacher", "admin")
    return _run(db, att.get_call, db, user, course_code, day, slot)


@router.put("/courses/{course_code}")
def save_call(course_code: str, body: CallIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "teacher", "admin")
    return _run(db, att.save_call, db, user, course_code, body.day, body.slot,
                [e.model_dump() for e in body.entries])


# --------------------------------------------------------------------------- élève, parent
@router.get("/me")
def mine(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "student")
    return att.history(db, user)


@router.get("/children/{student_id}")
def child(student_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "parent")
    from app.services import guardians as gd

    try:
        return _run(db, att.child_history, db, user, student_id)
    except gd.GuardianError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


class JustifyIn(BaseModel):
    reason: str
    comment: str | None = Field(None, max_length=1000)


@router.post("/records/{record_id}/justify")
def justify(record_id: uuid.UUID, body: JustifyIn, db: Session = Depends(get_db),
            user: m.User = Depends(current_user)):
    _role(user, "parent")
    return _run(db, att.justify, db, user, record_id, body.reason, body.comment)


# --------------------------------------------------------------------------- vie scolaire
class ReviewIn(BaseModel):
    decision: str
    comment: str | None = Field(None, max_length=1000)
    reason: str | None = None


@router.get("/school")
def school(day: date | None = None, institution_id: uuid.UUID | None = None, db: Session = Depends(get_db),
           user: m.User = Depends(current_user)):
    _role(user, "admin")
    iid = institution_id or user.institution_id
    if iid is None:
        raise HTTPException(404, "Établissement inconnu")
    return _run(db, att.school_overview, db, user, iid, day or att.today(db, iid))


@router.post("/records/{record_id}/review")
def review(record_id: uuid.UUID, body: ReviewIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    _role(user, "admin")
    return _run(db, att.review, db, user, record_id, body.decision, body.comment, body.reason)
