"""Capsules interactives côté enseignant : liste, aperçu dans le lecteur, validation ou rejet.

Les capsules proposées apparaissent aussi dans la file « À valider » (app/api/review.py). Elles se relisent une
par une, dans le lecteur, avant d'être validées : une capsule est ce que l'élève verra, mot pour mot.
"""
from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import course_pack_row, get_course, load_pack_cached
from app.auth.deps import can_access_course, require_roles
from app.db import get_db
from app.services import capsules as cs

router = APIRouter(prefix="/api/courses/{course_code}/capsules", tags=["capsules"])
teacher = require_roles("teacher", "admin")


def _course(db: Session, user: m.User, code: str) -> m.Course:
    course = get_course(db, code)
    if not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    return course


def capsule_out(db: Session, c: m.Capsule, pack) -> dict[str, Any]:
    if c.target_kind == "prerequisite" and c.target_code in pack.prerequisites:
        p = pack.prerequisites[c.target_code]
        target = {"kind": "prerequisite", "code": p.id, "label": p.label, "level": p.level}
    elif c.target_code in pack.misconceptions:
        x = pack.misconceptions[c.target_code]
        target = {"kind": "misconception", "code": x.id, "label": x.label, "level": None}
    else:
        target = {"kind": c.target_kind, "code": c.target_code, "label": c.target_code, "level": None}
    b = c.brique or {}
    return {"id": str(c.id), "code": c.code, "title": c.title, "status": c.status, "origin": c.origin,
            "guard": c.guard, "target": target, "objective": b.get("objectif"),
            "activities": [a.get("type") for a in b.get("activites") or []], "questions": len(b.get("quiz") or []),
            "students": db.scalar(select(func.count(func.distinct(m.CapsuleResult.student_id)))
                                  .where(m.CapsuleResult.capsule_id == c.id)) or 0}


@router.get("")
def list_capsules(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    course = _course(db, user, course_code)
    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    rows = db.scalars(select(m.Capsule).where(m.Capsule.pack_id == pack_row.id).order_by(m.Capsule.target_code))
    return [capsule_out(db, c, pack) for c in rows]


def _get(db: Session, course: m.Course, capsule_id: uuid.UUID) -> m.Capsule:
    c = db.get(m.Capsule, capsule_id)
    if c is None or c.pack_id != course_pack_row(db, course).id:
        raise HTTPException(404, "Capsule inconnue pour ce cours")
    return c


@router.get("/{capsule_id}")
def get_capsule(course_code: str, capsule_id: uuid.UUID, db: Session = Depends(get_db),
                user: m.User = Depends(teacher)):
    """Aperçu : la brique telle que l'élève la verra, quel que soit son statut."""
    course = _course(db, user, course_code)
    c = _get(db, course, capsule_id)
    return capsule_out(db, c, load_pack_cached(db, course_pack_row(db, course))) | {
        "brique": c.brique, "sources": [s for s in c.sources or [] if s.get("cited")]}


class DecisionIn(BaseModel):
    decision: Literal["validate", "reject"]


@router.post("/{capsule_id}/decision")
def decide_capsule(course_code: str, capsule_id: uuid.UUID, body: DecisionIn, db: Session = Depends(get_db),
                   user: m.User = Depends(teacher)):
    course = _course(db, user, course_code)
    c = _get(db, course, capsule_id)
    try:
        cs.decide(db, c, user, body.decision)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"id": str(c.id), "status": c.status}
