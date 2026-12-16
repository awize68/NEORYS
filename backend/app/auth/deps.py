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
from app.tenancy.permissions import has_permission, scope_of
from app.tenancy.rls import set_scope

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
    set_scope(db, scope_of(db, user).as_setting())  # RLS : la suite de la requête ne voit que ses établissements
    return user


def require_roles(*roles: str) -> Callable[..., m.User]:
    def dep(user: m.User = Depends(current_user)) -> m.User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Accès réservé : " + ", ".join(roles))
        return user

    return dep


def require_permission(permission: str) -> Callable[..., m.User]:
    """Le compte doit avoir ce droit sur au moins un périmètre ; le gestionnaire vérifie l'objet visé
    (`has_permission(..., institution_id=...)`)."""

    def dep(user: m.User = Depends(current_user), db: Session = Depends(get_db)) -> m.User:
        if not has_permission(db, user, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Droit requis : {permission}")
        return user

    return dep


def can_access_course(db: Session, user: m.User, course: m.Course) -> bool:
    if user.role == "admin":
        return user.institution_id in (None, course.institution_id)
    if user.role == "teacher":
        return course.teacher_id == user.id or db.get(m.CourseTeacher, (course.id, user.id)) is not None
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
