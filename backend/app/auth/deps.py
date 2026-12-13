"""Dépendances FastAPI : utilisateur courant et contrôle des rôles."""
from __future__ import annotations

import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import decode_token
from app.db import get_db

bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> m.User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    try:
        payload = decode_token(creds.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton invalide ou expiré") from exc
    user = db.get(m.User, uuid.UUID(payload["sub"]))
    if user is None or user.deleted_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Utilisateur inconnu")
    return user


def require_roles(*roles: str) -> Callable[..., m.User]:
    def dep(user: m.User = Depends(current_user)) -> m.User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Accès réservé : " + ", ".join(roles))
        return user

    return dep


def can_access_course(db: Session, user: m.User, course: m.Course) -> bool:
    if user.role == "admin":
        return user.institution_id in (None, course.institution_id)
    if user.role == "teacher":
        return course.teacher_id == user.id
    member = db.scalar(select(m.GroupMember).where(m.GroupMember.group_id == course.group_id,
                                                   m.GroupMember.user_id == user.id))
    return member is not None


def can_access_student(db: Session, user: m.User, student: m.User, course: m.Course) -> bool:
    """Un élève ne voit que lui-même ; un enseignant, les élèves de ses cours ; l'admin, tout l'établissement."""
    if user.role == "student":
        return user.id == student.id
    if not can_access_course(db, user, course):
        return False
    member = db.scalar(select(m.GroupMember).where(m.GroupMember.group_id == course.group_id,
                                                   m.GroupMember.user_id == student.id))
    return member is not None
