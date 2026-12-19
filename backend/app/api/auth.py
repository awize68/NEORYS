from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth import oidc
from app.auth.deps import current_user
from app.auth.security import create_token, hash_password, verify_password
from app.config import get_settings
from app.db import get_db
from app.i18n.locales import SUPPORTED, user_locale
from app.services.provisioning import ProvisioningError, provision

router = APIRouter(prefix="/api/auth", tags=["authentification"])


class LoginIn(BaseModel):
    username: str
    password: str


def user_out(db: Session, u: m.User) -> dict:
    courses: list[m.Course] = []
    if u.role == "teacher":
        co = select(m.CourseTeacher.course_id).where(m.CourseTeacher.user_id == u.id)
        courses = list(db.scalars(select(m.Course).where((m.Course.teacher_id == u.id) | m.Course.id.in_(co))
                                  .order_by(m.Course.code)))
    elif u.role == "student":
        courses = list(db.scalars(select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id)
                                  .where(m.GroupMember.user_id == u.id).order_by(m.Course.code)))
    elif u.role == "parent":
        courses = []
    else:
        courses = list(db.scalars(select(m.Course).where(m.Course.institution_id == u.institution_id)
                                  .order_by(m.Course.code)))
    inst = db.get(m.Institution, u.institution_id) if u.institution_id else None
    locale, available = user_locale(db, u)
    return {"id": str(u.id), "code": u.code, "role": u.role, "display_name": u.display_name,
            "institution": inst.name if inst else None, "locale": locale, "locales": available,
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


class LocaleIn(BaseModel):
    locale: str | None


@router.patch("/me")
def update_me(body: LocaleIn, user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """Langue d'interface de la personne ; None revient à celle de l'établissement."""
    if body.locale is not None:
        _, available = user_locale(db, user)
        if body.locale not in available or body.locale not in SUPPORTED:
            raise HTTPException(422, f"Langue non proposée : {body.locale}")
    user.locale = body.locale
    db.commit()
    return user_out(db, user)


class PasswordIn(BaseModel):
    current: str
    new: str


@router.post("/me/password")
def change_password(body: PasswordIn, user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    """La personne choisit son mot de passe (un parent remplace le code reçu par e-mail ou sur sa carte)."""
    if not verify_password(body.current, user.password_hash):
        raise HTTPException(403, "Mot de passe actuel incorrect")
    if len(body.new) < 8:
        raise HTTPException(422, "Le nouveau mot de passe doit faire au moins 8 caractères")
    user.password_hash = hash_password(body.new)
    db.add(m.AuditLog(actor=f"user:{user.id}", action="user.password", object_type="app_user", object_id=user.id))
    db.commit()
    return {"ok": True}


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    """Comptes fictifs affichés sur l'écran de connexion (mode démonstration uniquement)."""
    s = get_settings()
    if not s.demo_mode:
        return {"enabled": False, "accounts": []}
    order = {"teacher": 0, "student": 1, "parent": 2, "admin": 3}
    users = sorted(db.scalars(select(m.User).where(m.User.deleted_at.is_(None),
                                                  m.User.password_hash.startswith("scrypt$"))),
                   key=lambda u: (order.get(u.role, 9), u.display_name))
    return {"enabled": True, "password": s.demo_password,
            "accounts": [{"username": u.username, "role": u.role, "display_name": u.display_name} for u in users]}


# --------------------------------------------------------------------------- connexion par l'ENT (Keycloak)
class OidcStartIn(BaseModel):
    redirect_uri: str


class OidcExchangeIn(BaseModel):
    code: str
    state: str
    flow: str


@router.get("/oidc/config")
def oidc_config():
    """L'écran de connexion n'affiche le bouton ENT que si la connexion est configurée."""
    s = get_settings()
    enabled = s.oidc_enabled and bool(s.oidc_issuer)
    return {"enabled": enabled, "label": s.oidc_button_label if enabled else None}


@router.post("/oidc/start")
def oidc_start(body: OidcStartIn):
    if not body.redirect_uri.startswith(("http://", "https://")) or not body.redirect_uri.endswith("/connexion/ent"):
        raise HTTPException(400, "Adresse de retour invalide")
    try:
        return oidc.start(body.redirect_uri)
    except oidc.OidcError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/oidc/exchange")
def oidc_exchange(body: OidcExchangeIn, db: Session = Depends(get_db)):
    """Retour de Keycloak : valide l'identité, crée ou met à jour le compte, ouvre une session NEORYS."""
    try:
        claims, logout_url = oidc.exchange(body.code, body.state, body.flow)
    except oidc.OidcError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    try:
        u = provision(db, claims)
    except ProvisioningError as exc:
        db.rollback()
        # La session Keycloak est ouverte : on donne de quoi la fermer (poste partagé, autre compte à essayer).
        return JSONResponse({"detail": str(exc), "logout_url": logout_url}, status_code=exc.status)
    db.add(m.AuditLog(actor=f"user:{u.username}", action="auth.ent_login", object_type="app_user", object_id=u.id))
    db.commit()
    return {"access_token": create_token(u.id, u.role), "token_type": "bearer", "user": user_out(db, u),
            "logout_url": logout_url}
