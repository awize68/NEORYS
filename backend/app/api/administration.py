"""Module Administration (lot S1) : le responsable d'établissement monte son établissement sans ENT.

Chaque route vérifie un droit nommé SUR l'établissement visé (app/tenancy/permissions.py). Par défaut,
l'établissement est celui du compte ; un administrateur de réseau précise `institution_id`.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.db import get_db
from app.services import administration as adm
from app.services import guardians as gd
from app.tenancy import settings as st
from app.tenancy.permissions import has_permission

router = APIRouter(prefix="/api/administration", tags=["administration de l'établissement"])


def _inst(db: Session, user: m.User, permission: str, institution_id: uuid.UUID | None) -> m.Institution:
    iid = institution_id or user.institution_id
    inst = db.get(m.Institution, iid) if iid else None
    if inst is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Établissement inconnu")
    if not has_permission(db, user, permission, institution_id=inst.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Droit requis sur cet établissement : {permission}")
    return inst


def _get(db: Session, model, oid: uuid.UUID, inst: m.Institution):  # noqa: ANN001
    obj = db.get(model, oid)
    if obj is None or getattr(obj, "institution_id", None) != inst.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable dans cet établissement")
    return obj


def _run(db: Session, fn, *a, **kw):  # noqa: ANN001
    try:
        out = fn(*a, **kw)
    except adm.AdminError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return out


Inst = Query(None, description="Établissement ; par défaut celui du compte.")


@router.get("")
def overview(institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
             user: m.User = Depends(current_user)):
    inst = _inst(db, user, "institution.manage", institution_id)
    out = adm.overview(db, inst)
    n_guardians = gd.counts_by_student(db, inst)
    for u in out["users"]:
        if u["role"] == "student":
            u["guardians"] = n_guardians.get(uuid.UUID(u["id"]), 0)
    out["settings"] = {k: {"value": r.value, "source": r.source, "locked": r.locked_at is not None}
                       for k, r in st.resolve_all(db, inst.id).items()}
    return out


class InstitutionIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


@router.patch("/institution")
def rename_institution(body: InstitutionIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                       user: m.User = Depends(current_user)):
    """Nom de l'établissement, affiché dans l'en-tête de l'application."""
    inst = _inst(db, user, "institution.manage", institution_id)
    inst.name = body.name.strip()
    db.add(m.AuditLog(actor=f"user:{user.id}", action="institution.rename", object_type="institution",
                      object_id=inst.id, details={"name": inst.name}))
    db.commit()
    return {"name": inst.name}


class YearIn(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    label: str = Field(min_length=1, max_length=100)
    starts_on: date | None = None
    ends_on: date | None = None
    activate: bool = True


@router.post("/years")
def create_year(body: YearIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    inst = _inst(db, user, "institution.manage", institution_id)
    y = _run(db, adm.create_year, db, inst, body.code, body.label, body.starts_on, body.ends_on, body.activate)
    return {"id": str(y.id)}


class GroupIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    level: str | None = None
    school_year_id: uuid.UUID | None = None


@router.post("/groups")
def create_group(body: GroupIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                 user: m.User = Depends(current_user)):
    inst = _inst(db, user, "classes.manage", institution_id)
    g = _run(db, adm.create_group, db, inst, body.label, body.level, body.school_year_id)
    return {"id": str(g.id)}


class MembersIn(BaseModel):
    user_ids: list[uuid.UUID]


@router.put("/groups/{group_id}/members")
def set_members(group_id: uuid.UUID, body: MembersIn, institution_id: uuid.UUID | None = Inst,
                db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Remplace la liste des élèves de la classe."""
    inst = _inst(db, user, "classes.manage", institution_id)
    g = _get(db, m.Group, group_id, inst)
    students = [_get(db, m.User, u, inst) for u in body.user_ids]
    for gm in db.scalars(select(m.GroupMember).where(m.GroupMember.group_id == g.id)):
        db.delete(gm)
    db.flush()
    for s in students:
        db.add(m.GroupMember(group_id=g.id, user_id=s.id))
    db.commit()
    return {"students": len(students)}


class SubjectsIn(BaseModel):
    catalog: list[dict[str, str]]


@router.put("/subjects")
def set_subjects(body: SubjectsIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                 user: m.User = Depends(current_user)):
    """Catalogue des matières de l'établissement (remplace celui du pays ou du réseau, sauf verrou)."""
    inst = _inst(db, user, "settings.manage", institution_id)
    cat = [{"code": s["code"].strip(), "label": s["label"].strip()} for s in body.catalog
           if s.get("code", "").strip() and s.get("label", "").strip()]
    try:
        st.put(db, "institution", str(inst.id), "subjects.catalog", cat, by=user.id)
    except st.SettingError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return {"subjects": cat}


# Réglages qu'un responsable d'établissement change lui-même depuis « Mon établissement ».
SCHOOL_SETTINGS = {"grades.class_average": bool, "attendance.notify_parents": bool, "attendance.sms": bool}


class SettingIn(BaseModel):
    value: bool


@router.put("/settings/{key}")
def set_setting(key: str, body: SettingIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    """Change un réglage de l'établissement (liste fermée : moyenne de la classe montrée aux familles...)."""
    if key not in SCHOOL_SETTINGS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Réglage non modifiable ici")
    inst = _inst(db, user, "settings.manage", institution_id)
    try:
        st.put(db, "institution", str(inst.id), key, body.value, by=user.id)
    except st.SettingError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return {"key": key, "value": body.value}


class LevelsIn(BaseModel):
    catalog: list[dict]


@router.put("/levels")
def set_levels(body: LevelsIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
               user: m.User = Depends(current_user)):
    """Niveaux de l'année et matières de chaque niveau ; les classes de ces niveaux reçoivent leurs dossiers."""
    inst = _inst(db, user, "settings.manage", institution_id)
    return {"levels": _run(db, adm.set_levels, db, inst, body.catalog, user)}


class LevelIn(BaseModel):
    level: str | None


@router.put("/groups/{group_id}/level")
def set_group_level(group_id: uuid.UUID, body: LevelIn, institution_id: uuid.UUID | None = Inst,
                    db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Affecte la classe (cohorte) à un niveau : elle reçoit un dossier par matière de ce niveau."""
    inst = _inst(db, user, "classes.manage", institution_id)
    g = _get(db, m.Group, group_id, inst)
    created = _run(db, adm.assign_level, db, inst, g, body.level)
    return {"folders_created": [c.label for c in created]}


class AccountIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    role: str = "student"
    group_id: uuid.UUID | None = None
    email: str | None = None


@router.post("/users")
def create_user(body: AccountIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    """Crée un compte ; le code de connexion n'est renvoyé qu'une fois (carte imprimable)."""
    inst = _inst(db, user, "users.manage", institution_id)
    g = _get(db, m.Group, body.group_id, inst) if body.group_id else None

    def go():
        u, cred = adm.create_account(db, inst, body.role, body.display_name, by=user, email=body.email)
        if g is not None and body.role == "student":
            db.add(m.GroupMember(group_id=g.id, user_id=u.id))
            cred.group = g.label
        return cred

    return asdict(_run(db, go))


@router.post("/users/{user_id}/reset-code")
def reset_code(user_id: uuid.UUID, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Nouveau code de connexion. Le responsable pour tous ; l'enseignant pour les élèves de ses classes."""
    target = db.get(m.User, user_id)
    if target is None or target.institution_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte inconnu")
    allowed = has_permission(db, user, "users.manage", institution_id=target.institution_id)
    if not allowed and target.role == "student" and has_permission(db, user, "students.reset_code",
                                                                   institution_id=target.institution_id):
        mine = select(m.Course.group_id).outerjoin(m.CourseTeacher, m.CourseTeacher.course_id == m.Course.id) \
            .where((m.Course.teacher_id == user.id) | (m.CourseTeacher.user_id == user.id))
        allowed = db.scalar(select(m.GroupMember).where(m.GroupMember.user_id == target.id,
                                                        m.GroupMember.group_id.in_(mine))) is not None
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous ne pouvez pas réinitialiser ce compte")
    return asdict(_run(db, adm.reset_code, db, target, user))


@router.delete("/users/{user_id}")
def deactivate(user_id: uuid.UUID, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
               user: m.User = Depends(current_user)):
    inst = _inst(db, user, "users.manage", institution_id)
    target = _get(db, m.User, user_id, inst)
    if target.id == user.id:
        raise HTTPException(422, "Impossible de désactiver son propre compte")
    from datetime import UTC, datetime

    target.deleted_at = datetime.now(UTC)
    db.add(m.AuditLog(actor=f"user:{user.id}", action="user.deactivate", object_type="app_user",
                      object_id=target.id))
    db.commit()
    return {"ok": True}


class CourseIn(BaseModel):
    group_id: uuid.UUID
    discipline: str
    teacher_ids: list[uuid.UUID] = []


@router.post("/courses")
def create_course(body: CourseIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                  user: m.User = Depends(current_user)):
    inst = _inst(db, user, "classes.manage", institution_id)
    g = _get(db, m.Group, body.group_id, inst)
    crs = _run(db, adm.create_course, db, inst, g, body.discipline, body.teacher_ids)
    return {"id": str(crs.id), "code": crs.code}


class TeachersIn(BaseModel):
    teacher_ids: list[uuid.UUID]


@router.put("/courses/{course_id}/teachers")
def set_teachers(course_id: uuid.UUID, body: TeachersIn, institution_id: uuid.UUID | None = Inst,
                 db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    inst = _inst(db, user, "classes.manage", institution_id)
    crs = _get(db, m.Course, course_id, inst)
    _run(db, adm.set_course_teachers, db, crs, body.teacher_ids)
    return {"ok": True}


class ImportIn(BaseModel):
    content: str = Field(min_length=1, max_length=2_000_000)
    mapping: dict[str, int] | None = None
    default_role: str = "student"


@router.post("/import/preview")
def import_preview(body: ImportIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    """Colonnes détectées, correspondance proposée et aperçu, sans rien écrire."""
    inst = _inst(db, user, "users.import", institution_id)
    try:
        headers, rows = adm.parse_csv(body.content)
        mapping = body.mapping or adm.suggest_mapping(headers)
        rep = adm.import_people(db, inst, body.content, mapping, body.default_role, dry_run=True)
    except adm.AdminError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        db.rollback()
    return {"headers": headers, "fields": list(adm.FIELDS), "mapping": mapping, "rows": rows[:5],
            "total": len(rows), "to_create": len(rep.created), "to_update": rep.updated, "errors": rep.errors,
            "guardians": rep.guardians}


@router.post("/import")
def import_commit(body: ImportIn, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                  user: m.User = Depends(current_user)):
    """Crée les comptes et les classes ; renvoie une seule fois les codes des nouveaux comptes."""
    inst = _inst(db, user, "users.import", institution_id)
    rep = _run(db, adm.import_people, db, inst, body.content, body.mapping, body.default_role, by=user)
    return {"created": [asdict(c) for c in rep.created], "updated": rep.updated,
            "groups_created": rep.groups_created, "errors": rep.errors, "guardians": rep.guardians}


# --------------------------------------------------------------------------- parents (espace Vie de classe, VC1)
class GuardianIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    phone: str = Field(min_length=6, max_length=32)
    relation: str = "guardian"
    legal: bool = True
    receives_grades: bool = True


def _student(db: Session, user: m.User, student_id: uuid.UUID, institution_id: uuid.UUID | None):
    inst = _inst(db, user, "guardians.manage", institution_id)
    s = _get(db, m.User, student_id, inst)
    if s.role != "student":
        raise HTTPException(404, "Élève inconnu")
    return inst, s


@router.get("/students/{student_id}/guardians")
def list_guardians(student_id: uuid.UUID, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    _, s = _student(db, user, student_id, institution_id)
    return {"student": {"id": str(s.id), "display_name": s.display_name}, "guardians": gd.guardians_out(db, s)}


@router.post("/students/{student_id}/guardians")
def add_guardian(student_id: uuid.UUID, body: GuardianIn, institution_id: uuid.UUID | None = Inst,
                 db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Relie un parent à l'élève. Un nouveau compte reçoit son code par e-mail (si un SMTP est configuré) et sur
    une carte imprimable ; une adresse déjà connue rattache l'enfant au compte existant."""
    inst, s = _student(db, user, student_id, institution_id)
    try:
        res = gd.link_guardian(db, inst, s, display_name=body.display_name, email=body.email, phone=body.phone,
                               relation=body.relation, legal=body.legal, receives_grades=body.receives_grades,
                               by=user)
    except gd.GuardianError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from exc
    db.commit()
    return {"guardians": gd.guardians_out(db, s), "credential": asdict(res.credential) if res.credential else None,
            "emailed": res.emailed}


@router.delete("/guardians/{link_id}")
def remove_guardian(link_id: uuid.UUID, institution_id: uuid.UUID | None = Inst, db: Session = Depends(get_db),
                    user: m.User = Depends(current_user)):
    inst = _inst(db, user, "guardians.manage", institution_id)
    link = _get(db, m.Guardianship, link_id, inst)
    gd.unlink(db, link, user)
    db.commit()
    return {"ok": True}
