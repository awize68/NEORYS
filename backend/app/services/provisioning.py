"""Comptes créés à la première connexion par l'ENT, à partir des seuls attributs transmis par Keycloak (docs/11).

Rien à saisir pour l'enseignant : l'élève est inscrit dans sa classe (attribut DIV), l'enseignant reçoit un cours
par classe et par discipline enseignée (DIV, P_MAT) dès qu'un pack de cette discipline est installé.

Minimisation (élèves mineurs) : on garde l'identifiant opaque de l'ENT, le rôle, l'établissement, les classes et
un nom d'affichage réduit (prénom et initiale par défaut). Aucun e-mail, aucune date de naissance, aucun
identifiant national, aucun mot de passe.
"""
from __future__ import annotations

import hashlib
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.config import Settings, get_settings
from app.i18n.messages import tr
from app.services import plans
from app.tenancy import refs
from app.tenancy.permissions import grant_default

NO_PASSWORD = "!ent"
"""Valeur de `password_hash` d'un compte ENT : verify_password la refuse toujours."""

DISCIPLINE_LABELS = {"mathematiques": "Mathématiques", "francais": "Français"}


class ProvisioningError(Exception):
    def __init__(self, message: str, status: int = 403):
        super().__init__(message)
        self.status = status


@dataclass
class EntProfile:
    """Attributs utiles du jeton d'identité, déjà normalisés."""

    subject: str
    role: str
    uai: str
    classes: list[tuple[str, str]] = field(default_factory=list)
    """(code, libellé) de chaque classe."""
    disciplines: list[str] = field(default_factory=list)
    given_name: str = ""
    family_name: str = ""
    civility: str = ""
    children: list[str] = field(default_factory=list)
    """Parent : identifiants opaques (IDO) de ses enfants, transmis par l'ENT. Rien d'autre sur eux."""


def _list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    return [str(x).strip() for x in v if str(x).strip()]


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()


def _pairs(spec: str) -> list[tuple[str, str]]:
    return [(k.strip(), v.strip()) for k, v in (p.split("=", 1) for p in spec.split(",") if "=" in p)]


def _split_code(value: str) -> tuple[str, str]:
    """« 3A##3e A » (forme du GAR, code puis libellé) ou « 3A »."""
    code, _, label = value.partition("##")
    return code.strip(), (label or code).strip()


def profile_from_claims(claims: dict[str, Any], s: Settings | None = None) -> EntProfile:
    s = s or get_settings()
    roles = {k.lower(): v for k, v in _pairs(s.oidc_role_map)} | {
        "student": "student", "teacher": "teacher", "parent": "parent"}
    found = {roles[p.lower()] for p in _list(claims.get("ent_profils")) if p.lower() in roles}
    # Un enseignant qui est aussi parent d'élève se connecte en enseignant (un compte par rôle viendra plus tard).
    role = next((r for r in ("teacher", "student", "parent") if r in found), None)
    if role is None:
        raise ProvisioningError(tr("ent.profile"))
    uai = (_list(claims.get("ent_uai")) or [""])[0].upper()
    if not uai:
        raise ProvisioningError(tr("ent.noUai"))
    subject = (_list(claims.get("ent_ido")) or [str(claims.get("sub") or "")])[0]
    if not subject:
        raise ProvisioningError(tr("ent.noId"), 401)
    disc_map = [(_fold(k), v) for k, v in _pairs(s.oidc_discipline_map)]
    disciplines: list[str] = []
    for mat in _list(claims.get("ent_matieres")):
        for key, disc in disc_map:
            if key in _fold(mat) and disc not in disciplines:
                disciplines.append(disc)
    return EntProfile(subject=subject, role=role, uai=uai,
                      classes=[_split_code(c) for c in _list(claims.get("ent_classes"))], disciplines=disciplines,
                      given_name=str(claims.get("given_name") or "").strip(),
                      family_name=str(claims.get("family_name") or "").strip(),
                      civility=(_list(claims.get("ent_civilite")) or [""])[0],
                      children=_list(claims.get("ent_enfants")) if role == "parent" else [])


def display_name(p: EntProfile, s: Settings) -> str:
    if p.role == "parent":
        return " ".join(x for x in (p.given_name, p.family_name) if x) or "Parent"
    if p.role == "teacher":
        if p.civility and p.family_name:
            return f"{p.civility} {p.family_name}"
        return " ".join(x for x in (p.given_name, p.family_name) if x) or "Enseignant"
    if s.oidc_student_name == "complet":
        name = " ".join(x for x in (p.given_name, p.family_name) if x)
    elif s.oidc_student_name == "prenom":
        name = p.given_name
    else:
        name = p.given_name + (f" {p.family_name[0]}." if p.family_name else "")
    return name.strip() or "Élève"


def provision(db: Session, claims: dict[str, Any], s: Settings | None = None) -> m.User:
    """Retrouve ou crée le compte, puis aligne ses classes (et ses cours, pour un enseignant) sur l'ENT."""
    s = s or get_settings()
    p = profile_from_claims(claims, s)
    inst_id = refs.find(db, refs.UAI, "institution", p.uai)
    inst = db.get(m.Institution, inst_id) if inst_id else None
    if inst is None:
        raise ProvisioningError(tr("ent.unknownSchool", uai=p.uai))
    link = db.scalar(select(m.ExternalIdentity).where(m.ExternalIdentity.provider == s.oidc_provider_name,
                                                      m.ExternalIdentity.subject == p.subject))
    user = db.get(m.User, link.user_id) if link else None
    if user is not None and (user.deleted_at is not None or user.institution_id != inst.id):
        raise ProvisioningError(tr("ent.inactive"))
    if user is not None and user.role == "admin":
        raise ProvisioningError(tr("ent.admin"))
    if user is None:
        digest = hashlib.sha256(f"{s.oidc_provider_name}:{p.subject}".encode()).hexdigest()[:12]
        user = m.User(institution_id=inst.id, role=p.role, display_name=display_name(p, s),
                      username=f"ent-{digest}", password_hash=NO_PASSWORD)
        db.add(user)
        db.flush()
        grant_default(db, user)
        link = m.ExternalIdentity(provider=s.oidc_provider_name, subject=p.subject, user_id=user.id)
        db.add(link)
        db.add(m.AuditLog(actor="system:ent", action="user.provision", object_type="app_user", object_id=user.id,
                          details={"role": p.role, "uai": p.uai}))
    elif user.password_hash == NO_PASSWORD:
        # Compte né de l'ENT : l'ENT fait foi (changement de nom, passage élève -> enseignant impossible ici).
        user.display_name = display_name(p, s)
        user.role = p.role
    link.last_login_at = datetime.now(UTC)
    if p.role == "parent":
        _sync_children(db, inst, user, p, s)
    else:
        groups = _sync_groups(db, inst, user, p)
        if p.role == "teacher":
            _sync_courses(db, inst, user, groups, p.disciplines, s)
    db.flush()
    return user


def _sync_children(db: Session, inst: m.Institution, parent: m.User, p: EntProfile, s: Settings) -> None:
    """Relie le parent aux enfants que l'ENT lui attribue, s'ils ont déjà un compte NEORYS dans l'établissement.

    Le consentement n'est pas donné par l'ENT : le parent accepte la charte à sa première visite, enfant par
    enfant, comme un parent invité par l'établissement (docs/22). Pour un compte parent né de l'ENT, l'ENT fait
    foi : un enfant qui n'est plus dans sa liste est délié."""
    wanted: set[uuid.UUID] = set()
    for ido in p.children:
        uid = db.scalar(select(m.ExternalIdentity.user_id).where(m.ExternalIdentity.provider == s.oidc_provider_name,
                                                                 m.ExternalIdentity.subject == ido))
        child = db.get(m.User, uid) if uid else None
        if child is None or child.role != "student" or child.institution_id != inst.id or child.deleted_at:
            continue  # enfant pas encore connecté à NEORYS : il sera relié à la prochaine connexion du parent
        wanted.add(child.id)
        if db.scalar(select(m.Guardianship).where(m.Guardianship.guardian_id == parent.id,
                                                  m.Guardianship.student_id == child.id)) is None:
            db.add(m.Guardianship(guardian_id=parent.id, student_id=child.id, institution_id=inst.id,
                                  relation="guardian", legal=True, receives_grades=True))
            db.add(m.AuditLog(actor="system:ent", action="guardian.link", object_type="app_user",
                              object_id=child.id, details={"guardian": str(parent.id), "source": "ent"}))
    if parent.password_hash == NO_PASSWORD:
        for g in db.scalars(select(m.Guardianship).where(m.Guardianship.guardian_id == parent.id)):
            if g.student_id not in wanted:
                db.add(m.AuditLog(actor="system:ent", action="guardian.unlink", object_type="app_user",
                                  object_id=g.student_id, details={"guardian": str(parent.id), "source": "ent"}))
                db.delete(g)


def _sync_groups(db: Session, inst: m.Institution, user: m.User, p: EntProfile) -> list[m.Group]:
    groups = []
    for code, label in p.classes:
        gid = refs.find(db, refs.ENT_CLASS, "group", code, scope_id=inst.id)
        g = db.get(m.Group, gid) if gid else None
        if g is None:
            year = db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id,
                                                        m.SchoolYear.status == "active")
                             .order_by(m.SchoolYear.starts_on.desc().nulls_last()).limit(1))
            g = m.Group(code=f"{inst.code}-{code}"[:64], institution_id=inst.id, label=label,
                        school_year_id=year.id if year else None)
            db.add(g)
            db.flush()
            refs.set_ref(db, refs.ENT_CLASS, "group", g.id, code, scope_id=inst.id)
        groups.append(g)
    if user.role != "student":
        return groups
    wanted = {g.id for g in groups}
    managed = refs.objects_with(db, refs.ENT_CLASS, "group", scope_id=inst.id)
    current = set(db.scalars(select(m.GroupMember.group_id).where(m.GroupMember.user_id == user.id)))
    for gid in wanted - current:
        db.add(m.GroupMember(group_id=gid, user_id=user.id))
    stale = (current & managed) - wanted
    if stale:  # l'élève a changé de classe dans l'ENT
        db.execute(delete(m.GroupMember).where(m.GroupMember.user_id == user.id, m.GroupMember.group_id.in_(stale)))
    return groups


def _sync_courses(db: Session, inst: m.Institution, teacher: m.User, groups: list[m.Group], disciplines: list[str],
                  s: Settings) -> None:
    for g in groups:
        if g.teacher_id is None:
            g.teacher_id = teacher.id
        for disc in disciplines:
            packs = list(db.scalars(select(m.ChapterPack).where(m.ChapterPack.discipline == disc)
                                    .order_by(m.ChapterPack.code)))
            if not packs:
                continue  # discipline sans pack : rien à proposer à l'enseignant pour l'instant
            crs = db.scalar(select(m.Course).where(m.Course.group_id == g.id, m.Course.discipline == disc))
            if crs is not None:
                if crs.teacher_id is None:
                    crs.teacher_id = teacher.id
                continue  # cours déjà tenu par un collègue : on n'y touche pas
            pack = next((p for p in packs if p.code == s.default_pack), packs[0])
            crs = m.Course(code=f"CRS-{disc[:4].upper()}-{g.code}"[:64], institution_id=inst.id, discipline=disc,
                           label=f"{DISCIPLINE_LABELS.get(disc, disc.capitalize())} — {g.label}", group_id=g.id,
                           teacher_id=teacher.id)
            db.add(crs)
            db.flush()
            db.add(m.CourseTeacher(course_id=crs.id, user_id=teacher.id, role="main"))
            db.add(m.CoursePack(course_id=crs.id, pack_id=pack.id, pack_version=pack.version, status="published"))
            db.add(m.LearningSession(course_id=crs.id, code="S1", label="Séance 1", date=date.today()))
            db.flush()
            plans.ensure_plan(db, crs)
            db.add(m.AuditLog(actor="system:ent", action="course.provision", object_type="course",
                              object_id=crs.id, details={"group": g.code, "discipline": disc, "pack": pack.code}))
