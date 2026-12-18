"""Espace parent (lot VC1) : enfants, consentement, notes et avancement des parcours de révision."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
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
