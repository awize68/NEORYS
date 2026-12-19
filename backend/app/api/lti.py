"""Moodle et LTI 1.3 : bouton « Mon tuteur », écran du Responsable, « Ta note » et remédiation (docs/21-moodle.md)."""
from __future__ import annotations

import json
import uuid
from html import escape
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.api.auth import user_out
from app.api.common import get_course
from app.auth.deps import can_access_course, current_user, require_roles
from app.auth.security import create_token
from app.config import get_settings
from app.db import get_db, session_factory
from app.services import demo_moodle, lti, moodle
from app.services.lti import LtiError

router = APIRouter(prefix="/api/lti", tags=["moodle"])
grades = APIRouter(prefix="/api/grades", tags=["notes"])
admin = require_roles("admin")


def _page(message: str, status: int) -> HTMLResponse:
    return HTMLResponse(f'<!doctype html><meta charset="utf-8"><title>NEORYS</title>'
                        f'<div style="font-family:sans-serif;max-width:32rem;margin:4rem auto;text-align:center">'
                        f'<h1 style="font-size:1.2rem">NEORYS</h1><p>{escape(message)}</p></div>', status)


# --------------------------------------------------------------------------- lancement depuis Moodle
@router.get("/jwks")
def jwks():
    """Clés publiques de NEORYS (« Public keyset URL » à donner à Moodle)."""
    return lti.tool_jwks()


@router.api_route("/login", methods=["GET", "POST"])
async def login(request: Request, db: Session = Depends(get_db)):
    params = dict(request.query_params)
    if request.method == "POST":
        params |= {k: str(v) for k, v in (await request.form()).items()}
    try:
        return RedirectResponse(lti.login_redirect(db, params), 302)
    except LtiError as exc:
        return _page(str(exc), exc.status)


def _sync_job(platform_id: uuid.UUID, course_id: uuid.UUID) -> None:
    with session_factory()() as db:
        p, crs = db.get(m.LtiPlatform, platform_id), db.get(m.Course, course_id)
        try:
            moodle.sync(db, p, only=crs)
            db.commit()
        except moodle.MoodleError:
            db.rollback()


@router.post("/launch")
async def launch(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Moodle poste le jeton d'identité : NEORYS ouvre la session et mène l'élève à sa remédiation en attente."""
    form = await request.form()
    try:
        p, claims = lti.validate_launch(db, str(form.get("id_token") or ""), str(form.get("state") or ""))
        user = lti.provision(db, p, claims)
        crs = lti.context_course(db, p, user, claims)
    except LtiError as exc:
        db.rollback()
        return _page(str(exc), exc.status)
    if user.role == "student":
        rec = moodle.pending_for(db, user, crs)
        target = f"/moi/notes/{rec.id}" if rec else "/moi"
    else:
        target = f"/cours/{crs.code}" if crs else "/"
    db.add(m.AuditLog(actor=f"user:{user.username}", action="lti.launch", object_type="app_user", object_id=user.id,
                      details={"platform": p.name, "course": crs.code if crs else None}))
    db.commit()
    if crs is not None and p.ws_token:
        background.add_task(_sync_job, p.id, crs.id)
    t = lti.ticket(user, target)
    return HTMLResponse('<!doctype html><meta charset="utf-8"><title>NEORYS</title>'
                        f'<script>location.replace({json.dumps("/connexion/moodle#t=" + t)})</script>')


class TicketIn(BaseModel):
    ticket: str


@router.post("/exchange")
def exchange(body: TicketIn, db: Session = Depends(get_db)):
    try:
        uid, target = lti.redeem(body.ticket)
    except LtiError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    u = db.get(m.User, uid)
    if u is None or u.deleted_at is not None:
        raise HTTPException(401, "Compte inconnu")
    return {"access_token": create_token(u.id, u.role), "user": user_out(db, u), "target": target}


# --------------------------------------------------------------------------- simulateur (mode démonstration)
def _demo(db: Session) -> m.LtiPlatform:
    p = demo_moodle.platform(db) if get_settings().demo_mode else None
    if p is None:
        raise HTTPException(404, "Simulateur Moodle absent (mode démonstration, commande demo-moodle).")
    return p


@router.get("/demo/start")
def demo_start(user: str, db: Session = Depends(get_db)):
    _demo(db)
    if user not in demo_moodle.USERS:
        raise HTTPException(404, "Utilisateur inconnu du Moodle de démonstration")
    return RedirectResponse(demo_moodle.start_url(user), 302)


@router.get("/demo/auth")
def demo_auth(request: Request, db: Session = Depends(get_db)):
    _demo(db)
    try:
        return HTMLResponse(demo_moodle.auth_page(dict(request.query_params)))
    except LtiError as exc:
        return _page(str(exc), exc.status)


# --------------------------------------------------------------------------- écran du Responsable
class PlatformIn(BaseModel):
    name: str = Field("Moodle", max_length=200)
    issuer: str = Field(min_length=8, max_length=500)
    client_id: str = Field(min_length=1, max_length=255)
    deployment_ids: list[str] = []
    tool_url: str = Field(min_length=8, max_length=500)
    auth_login_url: str = ""
    jwks_url: str = ""
    ws_token: str | None = None
    send_messages: bool = True
    active: bool = True


def _platform_out(db: Session, p: m.LtiPlatform) -> dict[str, Any]:
    links = [{"context": ctx, "course": {"code": c.code, "label": c.label}} for c, ctx in moodle.linked_courses(db, p)]
    return {"id": str(p.id), "name": p.name, "issuer": p.issuer, "client_id": p.client_id,
            "deployment_ids": p.deployment_ids, "tool_url": p.tool_url, "auth_login_url": p.auth_login_url,
            "jwks_url": p.jwks_url, "ws_url": p.ws_url, "has_ws_token": bool(p.ws_token),
            "send_messages": p.send_messages, "active": p.active, "last_sync_at": p.last_sync_at,
            "last_sync_report": p.last_sync_report, "courses": links,
            "demo": p.ws_url == "demo:", "demo_users": list(demo_moodle.USERS) if p.ws_url == "demo:" else [],
            "tool": {"login": p.tool_url.rstrip("/") + "/api/lti/login", "launch": lti.launch_url(p),
                     "jwks": p.tool_url.rstrip("/") + "/api/lti/jwks"}}


def _owned(db: Session, user: m.User, platform_id: str) -> m.LtiPlatform:
    try:
        p = db.get(m.LtiPlatform, uuid.UUID(platform_id))
    except ValueError:
        p = None
    if p is None or (user.institution_id and p.institution_id != user.institution_id):
        raise HTTPException(404, "Plateforme inconnue")
    return p


def _apply(p: m.LtiPlatform, body: PlatformIn) -> None:
    issuer = body.issuer.strip().rstrip("/")
    if not issuer.startswith(("https://", "http://")):
        raise HTTPException(422, "L'adresse de Moodle commence par https://")
    p.name, p.issuer, p.client_id = body.name.strip() or "Moodle", issuer, body.client_id.strip()
    p.deployment_ids = [d.strip() for d in body.deployment_ids if d.strip()]
    p.tool_url = body.tool_url.strip().rstrip("/")
    if p.ws_url != "demo:":  # adresses habituelles de Moodle, modifiables
        p.auth_login_url = body.auth_login_url.strip() or f"{issuer}/mod/lti/auth.php"
        p.jwks_url = body.jwks_url.strip() or f"{issuer}/mod/lti/certs.php"
        p.ws_url = f"{issuer}/webservice/rest/server.php"
    if body.ws_token is not None and body.ws_token.strip():
        p.ws_token = body.ws_token.strip()
    p.send_messages, p.active = body.send_messages, body.active


@router.get("/platforms")
def platforms(db: Session = Depends(get_db), user: m.User = Depends(admin)):
    q = select(m.LtiPlatform).order_by(m.LtiPlatform.created_at)
    if user.institution_id:
        q = q.where(m.LtiPlatform.institution_id == user.institution_id)
    return [_platform_out(db, p) for p in db.scalars(q)]


@router.post("/platforms", status_code=201)
def add_platform(body: PlatformIn, db: Session = Depends(get_db), user: m.User = Depends(admin)):
    if user.institution_id is None:
        raise HTTPException(409, "Compte sans établissement")
    p = m.LtiPlatform(institution_id=user.institution_id, issuer="", client_id="", auth_login_url="")
    _apply(p, body)
    db.add(p)
    db.add(m.AuditLog(actor=f"user:{user.username}", action="lti.platform.create", object_type="lti_platform",
                      object_id=p.id, details={"issuer": p.issuer}))
    db.commit()
    return _platform_out(db, p)


@router.patch("/platforms/{platform_id}")
def edit_platform(platform_id: str, body: PlatformIn, db: Session = Depends(get_db), user: m.User = Depends(admin)):
    p = _owned(db, user, platform_id)
    _apply(p, body)
    db.commit()
    return _platform_out(db, p)


@router.delete("/platforms/{platform_id}", status_code=204)
def delete_platform(platform_id: str, db: Session = Depends(get_db), user: m.User = Depends(admin)):
    p = _owned(db, user, platform_id)
    db.execute(delete(m.ExternalRef).where(m.ExternalRef.system == lti.provider_of(p)))
    db.execute(delete(m.ExternalIdentity).where(m.ExternalIdentity.provider == lti.provider_of(p)))
    db.delete(p)
    db.commit()


@router.post("/platforms/{platform_id}/sync")
def sync_platform(platform_id: str, db: Session = Depends(get_db), user: m.User = Depends(admin)):
    p = _owned(db, user, platform_id)
    try:
        moodle.sync(db, p)
    except moodle.MoodleError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return _platform_out(db, p)


class LinkIn(BaseModel):
    context: str = Field(min_length=1, max_length=100)
    course: str | None = None
    """Code du cours NEORYS ; vide : supprime le rattachement."""


@router.put("/platforms/{platform_id}/courses")
def link_course(platform_id: str, body: LinkIn, db: Session = Depends(get_db), user: m.User = Depends(admin)):
    """Corrige un rattachement « cours Moodle → cours NEORYS » fait automatiquement au premier lancement."""
    from app.tenancy import refs

    p = _owned(db, user, platform_id)
    system = lti.provider_of(p)
    db.execute(delete(m.ExternalRef).where(m.ExternalRef.system == system, m.ExternalRef.object_type == "course",
                                           m.ExternalRef.value == body.context.strip()))
    if body.course:
        crs = get_course(db, body.course)
        if crs.institution_id != p.institution_id:
            raise HTTPException(404, "Cours inconnu")
        refs.set_ref(db, system, "course", crs.id, body.context.strip())
    db.commit()
    return _platform_out(db, p)


# --------------------------------------------------------------------------- « Ta note » (élève)
student = require_roles("student")


def _fail(exc: moodle.MoodleError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


@grades.get("/me")
def my_grades(db: Session = Depends(get_db), user: m.User = Depends(student)):
    return moodle.my_grades(db, user)


@grades.get("/me/report")
def my_report(db: Session = Depends(get_db), user: m.User = Depends(student)):
    """Relevé de notes de l'élève, par matière (espace Vie de classe)."""
    from app.services import releve

    out = releve.report(db, user)
    db.commit()
    return out


@grades.get("/me/{record_id}")
def my_plan(record_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        out = moodle.plan(db, user, record_id)
    except moodle.MoodleError as exc:
        raise _fail(exc) from exc
    db.commit()
    return out


@grades.get("/me/{record_id}/next")
def my_plan_next(record_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    """Exercice suivant pendant l'accompagnement après ce contrôle (mode « après un contrôle »)."""
    from app.api.common import course_pack_row, load_pack_cached
    from app.services import remediation as rem

    try:
        out = moodle.plan(db, user, record_id)
    except moodle.MoodleError as exc:
        raise _fail(exc) from exc
    crs = get_course(db, out["course"]["code"])
    db.commit()
    return rem.next_out(out, load_pack_cached(db, course_pack_row(db, crs)))


# --------------------------------------------------------------------------- côté prof
def _course(db: Session, user: m.User, code: str) -> m.Course:
    crs = get_course(db, code)
    if not can_access_course(db, user, crs):
        raise HTTPException(403, "Accès refusé à ce cours")
    return crs


@grades.get("/courses/{course_code}")
def course_grades(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    if user.role == "student":
        raise HTTPException(403, "Accès réservé aux enseignants")
    return moodle.course_items(db, _course(db, user, course_code))


class CompetenciesIn(BaseModel):
    competencies: list[str] | None
    """None : NEORYS les déduit de nouveau automatiquement."""


@grades.patch("/items/{item_id}")
def edit_item(item_id: str, body: CompetenciesIn, db: Session = Depends(get_db),
              user: m.User = Depends(require_roles("teacher", "admin"))):
    try:
        item = db.get(m.GradeItem, uuid.UUID(item_id))
    except ValueError:
        item = None
    if item is None:
        raise HTTPException(404, "Contrôle inconnu")
    crs = _course(db, user, db.get(m.Course, item.course_id).code)
    try:
        if body.competencies is None:
            from app.ai.embeddings import LexicalEmbedder

            item.competencies_source, item.competencies_by = "auto", None
            try:
                moodle.infer(db, item, moodle.get_embedder())
            except moodle.EmbeddingUnavailable:
                moodle.infer(db, item, LexicalEmbedder())
        else:
            moodle.set_competencies(db, item, body.competencies, user)
    except moodle.MoodleError as exc:
        raise _fail(exc) from exc
    db.commit()
    return moodle.course_items(db, crs)
