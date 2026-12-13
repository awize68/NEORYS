from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.auth.security import create_token, verify_password
from app.config import get_settings
from app.db import get_db

router = APIRouter(prefix="/api/auth", tags=["authentification"])


class LoginIn(BaseModel):
    username: str
    password: str


def user_out(db: Session, u: m.User) -> dict:
    courses: list[m.Course] = []
    if u.role == "teacher":
        courses = list(db.scalars(select(m.Course).where(m.Course.teacher_id == u.id).order_by(m.Course.code)))
    elif u.role == "student":
        courses = list(db.scalars(select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id)
                                  .where(m.GroupMember.user_id == u.id).order_by(m.Course.code)))
    else:
        courses = list(db.scalars(select(m.Course).where(m.Course.institution_id == u.institution_id)
                                  .order_by(m.Course.code)))
    return {"id": str(u.id), "code": u.code, "role": u.role, "display_name": u.display_name,
            "pseudonym": u.pseudonym, "username": u.username,
            "courses": [{"code": c.code, "label": c.label} for c in courses]}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(m.User).where(m.User.username == body.username.strip().lower()))
    if u is None or u.deleted_at is not None or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    return {"access_token": create_token(u.id, u.role), "token_type": "bearer", "user": user_out(db, u)}


@router.get("/me")
def me(user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    return user_out(db, user)


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    """Comptes fictifs affichés sur l'écran de connexion (mode démonstration uniquement)."""
    s = get_settings()
    if not s.demo_mode:
        return {"enabled": False, "accounts": []}
    order = {"teacher": 0, "student": 1, "admin": 2}
    users = sorted(db.scalars(select(m.User).where(m.User.deleted_at.is_(None))),
                   key=lambda u: (order.get(u.role, 9), u.display_name))
    return {"enabled": True, "password": s.demo_password,
            "accounts": [{"username": u.username, "role": u.role, "display_name": u.display_name} for u in users]}
