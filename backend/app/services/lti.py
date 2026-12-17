"""NEORYS, outil LTI 1.3 : le bouton « Mon tuteur » de Moodle ouvre NEORYS sans mot de passe (docs/21-moodle.md).

Le Responsable déclare Moodle une fois pour tout l'établissement ; l'administrateur Moodle ajoute NEORYS comme
« outil externe » de site, affiché dans chaque cours. Aucun lien à poser par le prof.

Lancement (spécification IMS LTI 1.3, « OIDC third party initiated login ») :
1. Moodle appelle `/api/lti/login` (iss, login_hint, client_id…) ;
2. NEORYS renvoie le navigateur vers Moodle avec un `state` signé et un `nonce` ;
3. Moodle poste le jeton d'identité signé sur `/api/lti/launch` ;
4. NEORYS vérifie la signature (clés publiques de Moodle), l'émetteur, l'audience, le déploiement et le nonce,
   retrouve ou crée le compte, rattache le cours Moodle au cours NEORYS, puis ouvre une session par un ticket
   à usage unique (jamais de jeton de session dans une adresse).

Minimisation : comme pour l'ENT, on garde l'identifiant Moodle de la personne (le `sub`), son rôle, un nom
d'affichage réduit pour un élève ; ni e-mail d'élève, ni date de naissance.
"""
from __future__ import annotations

import hashlib
import secrets
import time
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models as m
from app.config import Settings, get_settings
from app.services.provisioning import NO_PASSWORD, EntProfile, display_name
from app.tenancy import refs
from app.tenancy.permissions import grant_default

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
STATE_TTL = timedelta(minutes=10)
TICKET_TTL = timedelta(seconds=90)
_transport: httpx.BaseTransport | None = None
"""Remplacé par les tests : ni Moodle ni réseau ne sont nécessaires pour les tester."""
_jwks_cache: dict[str, tuple[dict, float]] = {}
_used: dict[str, float] = {}
"""Nonces et tickets déjà servis (anti-rejeu), avec leur date d'expiration."""


class LtiError(Exception):
    """Lancement refusé ; le message est montré à la personne."""

    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


def provider_of(p: m.LtiPlatform) -> str:
    return f"lti:{p.id}"


def http(s: Settings | None = None) -> httpx.Client:
    return httpx.Client(timeout=(s or get_settings()).oidc_http_timeout, transport=_transport)


def _once(key: str, ttl: float) -> bool:
    now = time.time()
    for k in [k for k, exp in _used.items() if exp < now]:
        _used.pop(k, None)
    if key in _used:
        return False
    _used[key] = now + ttl
    return True


# --------------------------------------------------------------------------- clés de l'outil NEORYS
def key_dir(s: Settings | None = None) -> Path:
    return (s or get_settings()).storage_dir.parent / "lti"


def tool_private_key(s: Settings | None = None) -> tuple[bytes, str]:
    """Paire de clés RSA de NEORYS, créée au premier besoin dans var/lti/ (hors Git). Moodle la demande à
    l'inscription de l'outil (« Public keyset URL »)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    path = key_dir(s) / "tool_key.pem"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        path.chmod(0o600)
    pem = path.read_bytes()
    return pem, hashlib.sha256(pem).hexdigest()[:16]


def public_jwks(pem: bytes, kid: str) -> dict[str, Any]:
    from cryptography.hazmat.primitives import serialization

    pub = serialization.load_pem_private_key(pem, password=None).public_key()
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(pub, as_dict=True)
    return {"keys": [jwk | {"kid": kid, "alg": "RS256", "use": "sig"}]}


def tool_jwks(s: Settings | None = None) -> dict[str, Any]:
    return public_jwks(*tool_private_key(s))


# --------------------------------------------------------------------------- étape 1 : connexion initiée par Moodle
def find_platform(db: Session, issuer: str, client_id: str | None) -> m.LtiPlatform:
    q = select(m.LtiPlatform).where(m.LtiPlatform.issuer == issuer.rstrip("/"), m.LtiPlatform.active.is_(True))
    if client_id:
        q = q.where(m.LtiPlatform.client_id == client_id)
    found = list(db.scalars(q))
    if len(found) != 1:
        raise LtiError("Cette plateforme n'est pas déclarée dans NEORYS : le Responsable doit l'ajouter "
                       "(menu Outils, « Moodle »).", 404)
    return found[0]


def launch_url(p: m.LtiPlatform) -> str:
    return p.tool_url.rstrip("/") + "/api/lti/launch"


def login_redirect(db: Session, params: dict[str, str], s: Settings | None = None) -> str:
    s = s or get_settings()
    if not params.get("iss") or not params.get("login_hint"):
        raise LtiError("Demande de connexion incomplète (iss, login_hint).", 400)
    p = find_platform(db, params["iss"], params.get("client_id"))
    nonce = secrets.token_urlsafe(16)
    now = datetime.now(UTC)
    state = jwt.encode({"typ": "lti-state", "pid": str(p.id), "nonce": nonce, "iat": now, "exp": now + STATE_TTL},
                       s.jwt_secret, algorithm="HS256")
    q = {"scope": "openid", "response_type": "id_token", "response_mode": "form_post", "prompt": "none",
         "client_id": p.client_id, "redirect_uri": launch_url(p), "login_hint": params["login_hint"],
         "state": state, "nonce": nonce}
    if params.get("lti_message_hint"):
        q["lti_message_hint"] = params["lti_message_hint"]
    sep = "&" if "?" in p.auth_login_url else "?"
    return p.auth_login_url + sep + urlencode(q)


# --------------------------------------------------------------------------- étape 3 : jeton d'identité de Moodle
def _platform_keys(p: m.LtiPlatform, refresh: bool = False) -> jwt.PyJWKSet:
    if p.jwks:
        return jwt.PyJWKSet.from_dict(p.jwks)
    hit = _jwks_cache.get(p.jwks_url)
    if hit is None or refresh or time.monotonic() - hit[1] > 3600:
        try:
            with http() as c:
                r = c.get(p.jwks_url)
                r.raise_for_status()
                hit = (r.json(), time.monotonic())
        except (httpx.HTTPError, ValueError) as exc:
            raise LtiError(f"Les clés de {p.name} sont injoignables ({p.jwks_url}).", 502) from exc
        _jwks_cache[p.jwks_url] = hit
    return jwt.PyJWKSet.from_dict(hit[0])


def validate_launch(db: Session, id_token: str, state: str, s: Settings | None = None) -> tuple[m.LtiPlatform, dict]:
    s = s or get_settings()
    try:
        st = jwt.decode(state, s.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise LtiError("Le lancement a expiré : clique à nouveau sur le bouton dans ton cours.") from exc
    if st.get("typ") != "lti-state":
        raise LtiError("Lancement inattendu.")
    p = db.get(m.LtiPlatform, uuid.UUID(st["pid"]))
    if p is None or not p.active:
        raise LtiError("Cette plateforme n'est plus déclarée dans NEORYS.", 404)
    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
        keys = _platform_keys(p)
        key = next((k for k in keys.keys if k.key_id == kid), None)
        if key is None and not p.jwks:  # Moodle a changé de clé : on relit son jeu de clés une fois
            key = next((k for k in _platform_keys(p, refresh=True).keys if k.key_id == kid), None)
        if key is None:
            raise LtiError("Jeton de lancement signé par une clé inconnue.")
        claims = jwt.decode(id_token, key, algorithms=["RS256", "RS384", "RS512"], audience=p.client_id,
                            issuer=p.issuer, leeway=30)
    except jwt.PyJWTError as exc:
        raise LtiError("Jeton de lancement invalide.") from exc
    if not secrets.compare_digest(str(claims.get("nonce", "")), st["nonce"]) or not _once("n:" + st["nonce"], 900):
        raise LtiError("Lancement rejoué ou inattendu.")
    if p.deployment_ids and claims.get(CLAIM + "deployment_id") not in p.deployment_ids:
        raise LtiError("Ce déploiement de l'outil n'est pas déclaré dans NEORYS.", 403)
    if claims.get(CLAIM + "version") != "1.3.0":
        raise LtiError("Version de LTI non prise en charge (1.3.0 attendue).", 400)
    if claims.get(CLAIM + "message_type") != "LtiResourceLinkRequest":
        raise LtiError("Type de lancement non pris en charge.", 400)
    return p, claims


# --------------------------------------------------------------------------- comptes et cours
def role_of(claims: dict) -> str | None:
    roles = [str(r) for r in claims.get(CLAIM + "roles") or []]
    if any(r.endswith(("#Instructor", "#ContentDeveloper", "#TeachingAssistant", "#Mentor")) for r in roles):
        return "teacher"
    if any(r.endswith("#Learner") for r in roles):
        return "student"
    return None


def provision(db: Session, p: m.LtiPlatform, claims: dict, s: Settings | None = None) -> m.User:
    """Retrouve le compte : lien déjà fait, sinon même identifiant de connexion dans l'établissement (comptes
    créés par l'ENT ou à la main), sinon même e-mail pour un enseignant ; à défaut, crée le compte."""
    s = s or get_settings()
    role = role_of(claims)
    if role is None:
        raise LtiError("NEORYS est ouvert aux élèves et aux enseignants du cours.", 403)
    sub = str(claims.get("sub") or "")
    if not sub:
        raise LtiError("Moodle n'a pas transmis d'identifiant.", 400)
    provider = provider_of(p)
    link = db.scalar(select(m.ExternalIdentity).where(m.ExternalIdentity.provider == provider,
                                                      m.ExternalIdentity.subject == sub))
    user = db.get(m.User, link.user_id) if link else None
    if user is None:
        user = match_user(db, p, claims, role)
        if user is not None:
            link = m.ExternalIdentity(provider=provider, subject=sub, user_id=user.id)
            db.add(link)
    if user is not None and (user.deleted_at is not None or user.institution_id != p.institution_id):
        raise LtiError("Ce compte n'est plus actif dans NEORYS.", 403)
    if user is not None and user.role == "admin":
        raise LtiError("Un compte d'administration ne se connecte pas par Moodle.", 403)
    prof = EntProfile(subject=sub, role=role, uai="", given_name=str(claims.get("given_name") or "").strip(),
                      family_name=str(claims.get("family_name") or "").strip())
    if user is None:
        digest = hashlib.sha256(f"{provider}:{sub}".encode()).hexdigest()[:12]
        user = m.User(institution_id=p.institution_id, role=role, display_name=display_name(prof, s),
                      username=f"lti-{digest}", password_hash=NO_PASSWORD,
                      email=(claims.get("email") or None) if role == "teacher" else None)
        db.add(user)
        db.flush()
        grant_default(db, user)
        link = m.ExternalIdentity(provider=provider, subject=sub, user_id=user.id)
        db.add(link)
        db.add(m.AuditLog(actor="system:lti", action="user.provision", object_type="app_user", object_id=user.id,
                          details={"role": role, "platform": p.name}))
    elif user.username.startswith("lti-"):
        user.display_name = display_name(prof, s)  # compte né de Moodle : Moodle fait foi pour le nom
    link.last_login_at = datetime.now(UTC)
    db.flush()
    return user


def match_user(db: Session, p: m.LtiPlatform, claims: dict, role: str) -> m.User | None:
    ext = claims.get(CLAIM + "ext") or {}
    username = str(ext.get("user_username") or claims.get("preferred_username") or "").strip().lower()
    base = select(m.User).where(m.User.institution_id == p.institution_id, m.User.deleted_at.is_(None),
                                m.User.role == role)
    if username:
        u = db.scalar(base.where(m.User.username == username))
        if u is not None:
            return u
    email = str(claims.get("email") or "").strip().lower()
    if role == "teacher" and email:
        return db.scalar(base.where(m.User.email.ilike(email)))
    return None


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def courses_of(db: Session, user: m.User) -> list[m.Course]:
    if user.role == "teacher":
        co = select(m.CourseTeacher.course_id).where(m.CourseTeacher.user_id == user.id)
        q = select(m.Course).where(or_(m.Course.teacher_id == user.id, m.Course.id.in_(co)))
    else:
        q = select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id) \
            .where(m.GroupMember.user_id == user.id)
    return list(db.scalars(q.order_by(m.Course.code)))


def guess_course(courses: list[m.Course], title: str) -> m.Course | None:
    """Cours NEORYS d'un cours Moodle : celui dont la matière apparaît dans le titre Moodle, sinon le seul cours."""
    t = _fold(title)
    hits = [c for c in courses if c.discipline and _fold(c.discipline)[:5] in t]
    if len(hits) == 1:
        return hits[0]
    return courses[0] if len(courses) == 1 else None


def context_course(db: Session, p: m.LtiPlatform, user: m.User, claims: dict) -> m.Course | None:
    """Rattache le cours Moodle au cours NEORYS (une fois, automatiquement ; le Responsable peut corriger)."""
    ctx = claims.get(CLAIM + "context") or {}
    cid = str(ctx.get("id") or "")
    if not cid:
        return None
    system = provider_of(p)
    found = refs.find(db, system, "course", cid)
    crs = db.get(m.Course, found) if found else None
    if crs is None:
        crs = guess_course(courses_of(db, user), str(ctx.get("title") or ctx.get("label") or ""))
        if crs is None or refs.value_of(db, system, "course", crs.id):
            return None
        refs.set_ref(db, system, "course", crs.id, cid)
        db.add(m.AuditLog(actor="system:lti", action="course.link", object_type="course", object_id=crs.id,
                          details={"platform": p.name, "context": cid, "title": ctx.get("title")}))
    if user.role == "student" and crs.group_id and db.get(m.GroupMember, (crs.group_id, user.id)) is None:
        db.add(m.GroupMember(group_id=crs.group_id, user_id=user.id))  # élève arrivé par Moodle
    db.flush()
    return crs


# --------------------------------------------------------------------------- ticket de session
def ticket(user: m.User, target: str, s: Settings | None = None) -> str:
    s = s or get_settings()
    now = datetime.now(UTC)
    return jwt.encode({"typ": "lti-ticket", "sub": str(user.id), "target": target, "jti": secrets.token_urlsafe(12),
                       "iat": now, "exp": now + TICKET_TTL}, s.jwt_secret, algorithm="HS256")


def redeem(ticket_value: str, s: Settings | None = None) -> tuple[uuid.UUID, str]:
    s = s or get_settings()
    try:
        t = jwt.decode(ticket_value, s.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise LtiError("Le lien a expiré : clique à nouveau sur le bouton dans ton cours.") from exc
    if t.get("typ") != "lti-ticket" or not _once("t:" + t["jti"], 300):
        raise LtiError("Ce lien a déjà servi : clique à nouveau sur le bouton dans ton cours.")
    return uuid.UUID(t["sub"]), str(t.get("target") or "/")
