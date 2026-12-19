"""Module Administration (lot S1) : années, classes, matières, comptes, enseignements, import CSV.

Tout est rattaché à un établissement. Les comptes des élèves n'ont pas besoin d'e-mail : un identifiant et un code
de connexion, affiché une seule fois (carte imprimable) et réinitialisable par un responsable ou un enseignant.
"""
from __future__ import annotations

import csv
import io
import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.services import plans
from app.tenancy import refs
from app.tenancy import settings as st
from app.tenancy.permissions import grant

CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # sans 0/o, 1/l/i : lisible sur une carte imprimée
ACCOUNT_ROLES = {"student": ("student", "student"), "teacher": ("teacher", "teacher"),
                 "school_admin": ("admin", "school_admin")}
"""Rôle demandé → (rôle principal `app_user.role`, rôle sur l'établissement)."""
SIS_ID = "sis:id"
"""Identifiant de l'élève ou de l'enseignant dans le fichier importé (matricule) : un nouvel import met à jour."""


class AdminError(ValueError):
    pass


# --------------------------------------------------------------------------- comptes
def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", ".", t).strip(".")[:40] or "compte"


def unique_username(db: Session, display_name: str) -> str:
    base = _slug(display_name)
    name, n = base, 1
    while db.scalar(select(m.User.id).where(m.User.username == name)) is not None:
        n += 1
        name = f"{base}{n}"
    return name


def new_code(length: int = 6) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


@dataclass
class Credential:
    user_id: str
    display_name: str
    username: str
    code: str
    role: str
    group: str | None = None


def create_account(db: Session, inst: m.Institution, role: str, display_name: str, *, by: m.User | None = None,
                   email: str | None = None) -> tuple[m.User, Credential]:
    if role not in ACCOUNT_ROLES:
        raise AdminError(f"Rôle inconnu : {role}")
    display_name = display_name.strip()
    if not display_name:
        raise AdminError("Nom obligatoire.")
    main_role, scoped = ACCOUNT_ROLES[role]
    code = new_code()
    u = m.User(institution_id=inst.id, role=main_role, display_name=display_name, email=email or None,
               username=unique_username(db, display_name), password_hash=hash_password(code))
    db.add(u)
    db.flush()
    grant(db, u, scoped, "institution", str(inst.id), granted_by=by.id if by else None)
    db.add(m.AuditLog(actor=f"user:{by.id}" if by else "system", action="user.create", object_type="app_user",
                      object_id=u.id, details={"role": role}))
    return u, Credential(str(u.id), u.display_name, u.username, code, role)


def reset_code(db: Session, user: m.User, by: m.User) -> Credential:
    code = new_code()
    user.password_hash = hash_password(code)
    db.add(m.AuditLog(actor=f"user:{by.id}", action="user.reset_code", object_type="app_user", object_id=user.id))
    db.flush()
    return Credential(str(user.id), user.display_name, user.username, code, user.role)


# --------------------------------------------------------------------------- structure
def create_year(db: Session, inst: m.Institution, code: str, label: str, starts_on: date | None,
                ends_on: date | None, activate: bool = True) -> m.SchoolYear:
    if db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id, m.SchoolYear.code == code)):
        raise AdminError(f"L'année {code} existe déjà.")
    if activate:
        for y in db.scalars(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id,
                                                       m.SchoolYear.status == "active")):
            y.status = "archived"
    y = m.SchoolYear(institution_id=inst.id, code=code, label=label, starts_on=starts_on, ends_on=ends_on,
                     status="active" if activate else "planned")
    db.add(y)
    db.flush()
    return y


def active_year(db: Session, inst: m.Institution) -> m.SchoolYear | None:
    return db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id,
                                                m.SchoolYear.status == "active").limit(1))


def create_group(db: Session, inst: m.Institution, label: str, level: str | None,
                 school_year_id: uuid.UUID | None = None) -> m.Group:
    label = label.strip()
    if not label:
        raise AdminError("Nom de classe obligatoire.")
    year = db.get(m.SchoolYear, school_year_id) if school_year_id else active_year(db, inst)
    if year is not None and year.institution_id != inst.id:
        raise AdminError("Année d'un autre établissement.")
    g = m.Group(code=f"{inst.code}-{_slug(label)}-{uuid.uuid4().hex[:4]}"[:64], institution_id=inst.id,
                label=label, level=(level or "").strip() or None, school_year_id=year.id if year else None)
    db.add(g)
    db.flush()
    sync_folders(db, inst, g)
    return g


def subjects(db: Session, inst: m.Institution) -> list[dict]:
    cat = st.resolve(db, "subjects.catalog", inst.id).value or []
    enabled = st.resolve(db, "subjects.enabled", inst.id).value
    return [s for s in cat if enabled is None or s["code"] in enabled]


def levels(db: Session, inst: m.Institution) -> list[dict]:
    return st.resolve(db, "levels.catalog", inst.id).value or []


def set_levels(db: Session, inst: m.Institution, catalog: list[dict], by: m.User | None = None) -> list[dict]:
    """Enregistre les niveaux et leurs matières, puis crée les dossiers manquants des classes concernées."""
    known = {s["code"] for s in subjects(db, inst)}
    clean, seen = [], set()
    for lv in catalog:
        code = str(lv.get("code", "")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        subs = [x for x in lv.get("subjects", []) if x in known]
        clean.append({"code": code, "label": str(lv.get("label") or code).strip(), "subjects": subs})
    try:
        st.put(db, "institution", str(inst.id), "levels.catalog", clean, by=by.id if by else None)
    except st.SettingError as exc:
        raise AdminError(str(exc)) from exc
    for g in db.scalars(select(m.Group).where(m.Group.institution_id == inst.id, m.Group.level.is_not(None))):
        sync_folders(db, inst, g)
    return clean


def sync_folders(db: Session, inst: m.Institution, group: m.Group) -> list[m.Course]:
    """Un dossier (enseignement) par matière du niveau de la classe. N'ajoute que ce qui manque ; ne supprime
    jamais un dossier (il peut contenir des chapitres et des traces d'élèves)."""
    lv = next((x for x in levels(db, inst) if x["code"] == group.level), None)
    if lv is None:
        return []
    have = set(db.scalars(select(m.Course.discipline).where(m.Course.group_id == group.id)))
    return [create_course(db, inst, group, s, []) for s in lv["subjects"] if s not in have]


def assign_level(db: Session, inst: m.Institution, group: m.Group, level: str | None) -> list[m.Course]:
    if level and level not in {x["code"] for x in levels(db, inst)}:
        raise AdminError(f"Niveau inconnu : {level}")
    group.level = level or None
    db.flush()
    return sync_folders(db, inst, group)


def create_course(db: Session, inst: m.Institution, group: m.Group, discipline: str,
                  teacher_ids: list[uuid.UUID]) -> m.Course:
    """Enseignement = classe × matière × enseignant(s). Le pack de la matière est rattaché s'il existe."""
    labels = {s["code"]: s["label"] for s in subjects(db, inst)}
    if discipline not in labels:
        raise AdminError(f"Matière inconnue dans cet établissement : {discipline}")
    if group.institution_id != inst.id:
        raise AdminError("Classe d'un autre établissement.")
    if db.scalar(select(m.Course).where(m.Course.group_id == group.id, m.Course.discipline == discipline)):
        raise AdminError("Cette classe a déjà un enseignement dans cette matière.")
    teachers = [db.get(m.User, t) for t in teacher_ids]
    if any(t is None or t.institution_id != inst.id or t.role != "teacher" for t in teachers):
        raise AdminError("Enseignant inconnu dans cet établissement.")
    crs = m.Course(code=f"CRS-{discipline[:4].upper()}-{group.code}"[:64], institution_id=inst.id,
                   discipline=discipline, label=f"{labels[discipline]} — {group.label}", group_id=group.id,
                   teacher_id=teachers[0].id if teachers else None)
    db.add(crs)
    db.flush()
    for i, t in enumerate(teachers):
        db.add(m.CourseTeacher(course_id=crs.id, user_id=t.id, role="main" if i == 0 else "co"))
    pack = db.scalar(select(m.ChapterPack).where(m.ChapterPack.discipline == discipline)
                     .order_by(m.ChapterPack.code).limit(1))
    if pack is not None:
        db.add(m.CoursePack(course_id=crs.id, pack_id=pack.id, pack_version=pack.version))
    db.add(m.LearningSession(course_id=crs.id, code="S1", label="Séance 1", date=date.today()))
    db.flush()
    plans.ensure_plan(db, crs)
    return crs


def set_course_teachers(db: Session, crs: m.Course, teacher_ids: list[uuid.UUID]) -> None:
    for ct in db.scalars(select(m.CourseTeacher).where(m.CourseTeacher.course_id == crs.id)):
        db.delete(ct)
    db.flush()
    for i, t in enumerate(teacher_ids):
        u = db.get(m.User, t)
        if u is None or u.institution_id != crs.institution_id or u.role != "teacher":
            raise AdminError("Enseignant inconnu dans cet établissement.")
        db.add(m.CourseTeacher(course_id=crs.id, user_id=u.id, role="main" if i == 0 else "co"))
    crs.teacher_id = teacher_ids[0] if teacher_ids else None
    db.flush()


def overview(db: Session, inst: m.Institution) -> dict:
    years = list(db.scalars(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id)
                            .order_by(m.SchoolYear.created_at)))
    groups = list(db.scalars(select(m.Group).where(m.Group.institution_id == inst.id).order_by(m.Group.label)))
    counts = dict(db.execute(select(m.GroupMember.group_id, func.count()).group_by(m.GroupMember.group_id)).all())
    users = list(db.scalars(select(m.User).where(m.User.institution_id == inst.id, m.User.deleted_at.is_(None))
                            .order_by(m.User.display_name)))
    member_of: dict[uuid.UUID, list[uuid.UUID]] = {}
    for gm in db.scalars(select(m.GroupMember).where(m.GroupMember.group_id.in_([g.id for g in groups]))):
        member_of.setdefault(gm.user_id, []).append(gm.group_id)
    courses = list(db.scalars(select(m.Course).where(m.Course.institution_id == inst.id).order_by(m.Course.label)))
    cts: dict[uuid.UUID, list[str]] = {}
    for ct in db.scalars(select(m.CourseTeacher).where(m.CourseTeacher.course_id.in_([c.id for c in courses]))):
        cts.setdefault(ct.course_id, []).append(str(ct.user_id))
    return {
        "institution": {"id": str(inst.id), "code": inst.code, "name": inst.name, "type": inst.type,
                        "country": inst.country},
        "years": [{"id": str(y.id), "code": y.code, "label": y.label, "status": y.status,
                   "starts_on": y.starts_on, "ends_on": y.ends_on} for y in years],
        "groups": [{"id": str(g.id), "label": g.label, "level": g.level,
                    "school_year_id": str(g.school_year_id) if g.school_year_id else None,
                    "students": counts.get(g.id, 0)} for g in groups],
        "subjects": subjects(db, inst),
        "levels": levels(db, inst),
        "users": [{"id": str(u.id), "display_name": u.display_name, "username": u.username, "role": u.role,
                   "groups": [str(x) for x in member_of.get(u.id, [])],
                   **({"email": u.email, "phone": u.phone} if u.role == "parent" else {})} for u in users],
        "courses": [{"id": str(c.id), "code": c.code, "label": c.label, "discipline": c.discipline,
                     "group_id": str(c.group_id) if c.group_id else None,
                     "teacher_ids": cts.get(c.id) or ([str(c.teacher_id)] if c.teacher_id else [])} for c in courses],
    }


# --------------------------------------------------------------------------- import CSV
FIELDS = ("last_name", "first_name", "full_name", "group", "level", "role", "external_id", "email",
          "parent1_name", "parent1_email", "parent1_phone", "parent2_name", "parent2_email", "parent2_phone")
GUARDIAN_SLOTS = (1, 2)
"""Colonnes des parents d'un élève (espace Vie de classe) : nom, e-mail et téléphone, deux parents par ligne."""
SYNONYMS = {
    "last_name": ("nom", "nom de famille", "last name", "lastname", "surname", "family name", "apellido",
                  "apellidos", "sobrenome", "اللقب", "النسب"),
    "first_name": ("prenom", "prénom", "first name", "firstname", "given name", "nombre", "nome", "الاسم"),
    "full_name": ("nom complet", "nom et prenom", "full name", "name", "eleve", "élève", "student",
                  "nombre completo", "nome completo"),
    "group": ("classe", "class", "division", "groupe", "group", "form", "curso", "turma", "section", "القسم"),
    "level": ("niveau", "level", "grade", "nivel", "nível", "année", "annee", "year"),
    "role": ("role", "rôle", "profil", "profile", "type"),
    "external_id": ("identifiant", "matricule", "id", "numero", "numéro", "student id", "code", "ine",
                    "massar", "registration", "matrícula", "matricula"),
    "email": ("email", "e-mail", "mail", "courriel", "correo"),
    **{f"parent{i}_name": (f"parent {i}", f"parent{i}", f"nom parent {i}", f"responsable {i}",
                           f"responsable legal {i}", f"guardian {i}", f"parent {i} name", f"nombre tutor {i}",
                           f"nome responsavel {i}")
       for i in GUARDIAN_SLOTS},
    **{f"parent{i}_email": (f"email parent {i}", f"e-mail parent {i}", f"mail parent {i}", f"courriel parent {i}",
                            f"parent {i} email", f"parent {i} e-mail", f"guardian {i} email",
                            f"email responsable {i}", f"correo tutor {i}")
       for i in GUARDIAN_SLOTS},
    **{f"parent{i}_phone": (f"telephone parent {i}", f"téléphone parent {i}", f"tel parent {i}",
                            f"portable parent {i}", f"parent {i} phone", f"guardian {i} phone",
                            f"telephone responsable {i}", f"telefono tutor {i}", f"telefone responsavel {i}")
       for i in GUARDIAN_SLOTS},
}
ROLE_WORDS = {"student": ("eleve", "élève", "student", "alumno", "aluno", "pupil"),
              "teacher": ("enseignant", "professeur", "prof", "teacher", "docente", "professor")}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
                  .replace("_", " ").replace("-", " ")).strip()


def parse_csv(content: str) -> tuple[list[str], list[list[str]]]:
    content = content.lstrip("﻿")
    sample = content[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
    except csv.Error:
        class dialect(csv.excel):  # noqa: N801
            delimiter = ";" if sample.count(";") > sample.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(content), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise AdminError("Fichier vide.")
    return [h.strip() for h in rows[0]], rows[1:]


def suggest_mapping(headers: list[str]) -> dict[str, int]:
    """Champ NEORYS → indice de colonne, d'après le nom des colonnes (plusieurs langues)."""
    out: dict[str, int] = {}
    normed = [_norm(h) for h in headers]
    for f in FIELDS:
        for i, h in enumerate(normed):
            if i not in out.values() and h in {_norm(x) for x in SYNONYMS[f]}:
                out[f] = i
                break
    return out


@dataclass
class ImportReport:
    created: list[Credential] = field(default_factory=list)
    updated: int = 0
    groups_created: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    guardians: int = 0
    """Liens parent ↔ élève créés ou confirmés (en aperçu : parents valides trouvés dans le fichier)."""


def _cell(row: list[str], mapping: dict[str, int], f: str) -> str:
    i = mapping.get(f)
    return row[i].strip() if i is not None and i < len(row) else ""


def import_people(db: Session, inst: m.Institution, content: str, mapping: dict[str, int] | None,
                  default_role: str = "student", by: m.User | None = None, dry_run: bool = False) -> ImportReport:
    """Crée ou met à jour les comptes et les inscriptions en classe. Un identifiant (matricule) déjà connu met à
    jour le compte au lieu d'en créer un second ; les classes absentes sont créées dans l'année active."""
    headers, rows = parse_csv(content)
    mapping = mapping or suggest_mapping(headers)
    if not ({"last_name", "first_name"} & mapping.keys() or "full_name" in mapping):
        raise AdminError("Il faut au moins une colonne de nom (nom, prénom ou nom complet).")
    rep = ImportReport()
    groups = {g.label.lower(): g for g in db.scalars(select(m.Group).where(m.Group.institution_id == inst.id))}
    for n, row in enumerate(rows, start=2):
        name = _cell(row, mapping, "full_name") or " ".join(
            x for x in (_cell(row, mapping, "first_name"), _cell(row, mapping, "last_name")) if x)
        if not name:
            rep.errors.append(f"Ligne {n} : nom vide, ignorée.")
            continue
        role = default_role
        r = _norm(_cell(row, mapping, "role"))
        for key, words in ROLE_WORDS.items():
            if r and r in {_norm(w) for w in words}:
                role = key
        ext = _cell(row, mapping, "external_id")
        uid = refs.find(db, SIS_ID, "user", ext, scope_id=inst.id) if ext else None
        user = db.get(m.User, uid) if uid else None
        if dry_run:
            rep.updated += user is not None
            if user is None:
                rep.created.append(Credential("", name, "", "", role, _cell(row, mapping, "group") or None))
            if role == "student":
                _import_guardians(db, inst, None, row, mapping, n, rep, by)
            continue
        if user is None:
            user, cred = create_account(db, inst, role, name, by=by, email=_cell(row, mapping, "email"))
            if ext:
                refs.set_ref(db, SIS_ID, "user", user.id, ext, scope_id=inst.id)
            rep.created.append(cred)
        else:
            user.display_name = name
            rep.updated += 1
            cred = None
        label = _cell(row, mapping, "group")
        if label:
            g = groups.get(label.lower())
            if g is None:
                g = create_group(db, inst, label, _cell(row, mapping, "level"))
                groups[label.lower()] = g
                rep.groups_created.append(label)
            if role == "student" and db.get(m.GroupMember, (g.id, user.id)) is None:
                db.add(m.GroupMember(group_id=g.id, user_id=user.id))
            if cred is not None:
                cred.group = g.label
        if role == "student":
            _import_guardians(db, inst, user, row, mapping, n, rep, by)
    db.flush()
    return rep


def _guardian_cells(row: list[str], mapping: dict[str, int], i: int) -> tuple[str, str, str]:
    return (_cell(row, mapping, f"parent{i}_name"), _cell(row, mapping, f"parent{i}_email"),
            _cell(row, mapping, f"parent{i}_phone"))


def _import_guardians(db: Session, inst: m.Institution, student: m.User | None, row: list[str],
                      mapping: dict[str, int], n: int, rep: ImportReport, by: m.User | None) -> None:
    """Parents de la ligne : un compte par e-mail (réutilisé s'il existe), relié à l'élève. En aperçu (`student`
    vide), seule la validité de l'e-mail et du téléphone est vérifiée."""
    from app.services import guardians as gd

    for i in GUARDIAN_SLOTS:
        name, email, phone = _guardian_cells(row, mapping, i)
        if not (name or email or phone):
            continue
        try:
            gd.clean_email(email)
            gd.clean_phone(phone)
            if student is None:
                rep.guardians += 1
                continue
            res = gd.link_guardian(db, inst, student, display_name=name or email, email=email, phone=phone,
                                   by=by)
        except gd.GuardianError as exc:
            rep.errors.append(f"Ligne {n}, parent {i} : {exc}")
            continue
        rep.guardians += 1
        if res.credential is not None:
            rep.created.append(res.credential)
