"""Notifications de la personne connectée (élève, parent, enseignant) et ses choix d'e-mails."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import update
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.db import get_db
from app.services import notifications as nt

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("")
def mine(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return {"unread": nt.unread_count(db, user), "items": [nt.out(n, user) for n in nt.for_user(db, user)],
            "email": user.email is not None and user.email != ""}


@router.post("/{notification_id}/read")
def read(notification_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    n = db.get(m.Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification inconnue")
    n.read_at = n.read_at or datetime.now(UTC)
    db.commit()
    return {"unread": nt.unread_count(db, user)}


@router.post("/read-all")
def read_all(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    db.execute(update(m.Notification).where(m.Notification.user_id == user.id, m.Notification.read_at.is_(None))
               .values(read_at=datetime.now(UTC)))
    db.commit()
    return {"unread": 0}


@router.get("/prefs")
def get_prefs(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return {"email": nt.prefs(db, user)}


class PrefIn(BaseModel):
    kind: str
    email: bool


@router.put("/prefs")
def put_pref(body: PrefIn, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    try:
        nt.set_pref(db, user, body.kind, body.email)
    except ValueError as exc:
        raise HTTPException(422, f"Type de notification inconnu : {body.kind}") from exc
    db.commit()
    return {"email": nt.prefs(db, user)}
