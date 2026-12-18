"""Comptes parents (espace Vie de classe, lot VC1).

- Un parent a UN compte pour tous ses enfants, même dans deux établissements : son e-mail sert d'identifiant.
- L'e-mail et le téléphone sont obligatoires (décision du cadrage).
- Le lien parent ↔ élève (`guardianship`) porte le lien de parenté, la qualité de responsable légal, le droit de
  recevoir les notes et le consentement donné à la première connexion.
- Un parent ne voit rien de son enfant avant d'avoir accepté la charte et donné son consentement.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.models.organization import GUARDIAN_RELATIONS
from app.services import administration as adm
from app.services import notifications as notif
from app.tenancy import settings as st
from app.tenancy.permissions import grant

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RELATIONS = GUARDIAN_RELATIONS


class GuardianError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def clean_email(email: str | None) -> str:
    e = (email or "").strip().lower()
    if not EMAIL_RE.match(e):
        raise GuardianError("Adresse e-mail du parent invalide ou manquante.")
    return e


def clean_phone(phone: str | None) -> str:
    """Garde le « + » initial et les chiffres ; accepte les chiffres arabes orientaux."""
    p = (phone or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    digits = re.sub(r"\D", "", p)
    if not 6 <= len(digits) <= 15:
        raise GuardianError("Téléphone du parent invalide ou manquant.")
    return ("+" if p.startswith(("+", "00")) else "") + (digits[2:] if p.startswith("00") else digits)


@dataclass
class LinkResult:
    link: m.Guardianship
    parent: m.User
    credential: adm.Credential | None
    """Seulement quand le compte vient d'être créé : le code n'est montré qu'une fois."""
    emailed: bool = False


def link_guardian(db: Session, inst: m.Institution, student: m.User, *, display_name: str, email: str | None,
                  phone: str | None, relation: str = "guardian", legal: bool = True, receives_grades: bool = True,
                  by: m.User | None = None, send_email: bool = True) -> LinkResult:
    """Relie un parent à un élève ; crée le compte du parent s'il n'existe pas (même e-mail = même compte)."""
    if student.role != "student" or student.institution_id != inst.id:
        raise GuardianError("Élève inconnu dans cet établissement.", 404)
    if relation not in RELATIONS:
        raise GuardianError(f"Lien de parenté inconnu : {relation}")
    email_c, phone_c = clean_email(email), clean_phone(phone)
    display_name = (display_name or "").strip()
    if not display_name:
        raise GuardianError("Nom du parent obligatoire.")
    parent = db.scalar(select(m.User).where(m.User.username == email_c))
    cred, emailed = None, False
    if parent is not None and parent.role != "parent":
        raise GuardianError("Cette adresse e-mail est déjà celle d'un compte qui n'est pas un compte parent.", 409)
    if parent is None:
        code = adm.new_code()
        parent = m.User(institution_id=inst.id, role="parent", display_name=display_name, email=email_c,
                        phone=phone_c, username=email_c, password_hash=hash_password(code))
        db.add(parent)
        db.flush()
        cred = adm.Credential(str(parent.id), parent.display_name, parent.username, code, "parent")
        db.add(m.AuditLog(actor=f"user:{by.id}" if by else "system", action="user.create", object_type="app_user",
                          object_id=parent.id, details={"role": "parent"}))
        if send_email:
            emailed = notif.send_welcome(db, parent, code, inst.name)
    else:
        parent.phone = phone_c or parent.phone
        if parent.deleted_at is not None:
            parent.deleted_at = None
    grant(db, parent, "guardian", "institution", str(inst.id), granted_by=by.id if by else None)
    link = db.scalar(select(m.Guardianship).where(m.Guardianship.guardian_id == parent.id,
                                                  m.Guardianship.student_id == student.id))
    if link is None:
        link = m.Guardianship(guardian_id=parent.id, student_id=student.id, institution_id=inst.id,
                              created_by=by.id if by else None)
        db.add(link)
    link.relation, link.legal, link.receives_grades = relation, legal, receives_grades
    db.add(m.AuditLog(actor=f"user:{by.id}" if by else "system", action="guardian.link", object_type="app_user",
                      object_id=student.id, details={"guardian": str(parent.id), "relation": relation}))
    db.flush()
    if cred is not None:
        groups = guardian_groups(db, student)
        cred.group = f"{student.display_name}{' · ' + groups if groups else ''}"
    return LinkResult(link, parent, cred, emailed)


def unlink(db: Session, link: m.Guardianship, by: m.User) -> None:
    db.add(m.AuditLog(actor=f"user:{by.id}", action="guardian.unlink", object_type="app_user",
                      object_id=link.student_id, details={"guardian": str(link.guardian_id)}))
    db.delete(link)
    db.flush()


def guardian_groups(db: Session, student: m.User) -> str:
    return ", ".join(db.scalars(select(m.Group.label).join(m.GroupMember, m.GroupMember.group_id == m.Group.id)
                                .where(m.GroupMember.user_id == student.id).order_by(m.Group.label)))


def guardians_out(db: Session, student: m.User) -> list[dict[str, Any]]:
    rows = db.execute(select(m.Guardianship, m.User).join(m.User, m.User.id == m.Guardianship.guardian_id)
                      .where(m.Guardianship.student_id == student.id).order_by(m.Guardianship.created_at))
    return [{"id": str(g.id), "parent_id": str(u.id), "display_name": u.display_name, "email": u.email,
             "phone": u.phone, "relation": g.relation, "legal": g.legal, "receives_grades": g.receives_grades,
             "consent": g.consent_at is not None} for g, u in rows]


def counts_by_student(db: Session, inst: m.Institution) -> dict[uuid.UUID, int]:
    return dict(db.execute(select(m.Guardianship.student_id, func.count())
                           .where(m.Guardianship.institution_id == inst.id)
                           .group_by(m.Guardianship.student_id)).all())


# --------------------------------------------------------------------------- côté parent
def links_of(db: Session, parent: m.User) -> list[tuple[m.Guardianship, m.User]]:
    return list(db.execute(select(m.Guardianship, m.User).join(m.User, m.User.id == m.Guardianship.student_id)
                           .where(m.Guardianship.guardian_id == parent.id, m.User.deleted_at.is_(None))
                           .order_by(m.User.display_name)).tuples())


def link_for(db: Session, parent: m.User, student_id: uuid.UUID) -> tuple[m.Guardianship, m.User]:
    for g, s in links_of(db, parent):
        if s.id == student_id:
            return g, s
    raise GuardianError("Enfant inconnu.", 404)


def children(db: Session, parent: m.User) -> list[dict[str, Any]]:
    out = []
    for g, s in links_of(db, parent):
        inst = db.get(m.Institution, s.institution_id) if s.institution_id else None
        out.append({"id": str(s.id), "display_name": s.display_name, "groups": guardian_groups(db, s),
                    "institution": inst.name if inst else None, "relation": g.relation,
                    "consent": g.consent_at is not None, "receives_grades": g.receives_grades})
    return out


def give_consent(db: Session, parent: m.User, student_id: uuid.UUID) -> None:
    g, s = link_for(db, parent, student_id)
    if g.consent_at is None:
        g.consent_at = datetime.now(UTC)
        db.add(m.AuditLog(actor=f"user:{parent.id}", action="guardian.consent", object_type="app_user",
                          object_id=s.id))
    db.flush()


def child_overview(db: Session, parent: m.User, student_id: uuid.UUID) -> dict[str, Any]:
    """Ce que voit le parent : notes (avec la moyenne de la classe), et pour une note sous le seuil, l'avancement du
    parcours de révision avec le tuteur — sans les indices ni les réponses de l'enfant."""
    from app.services import moodle

    g, s = link_for(db, parent, student_id)
    inst = db.get(m.Institution, s.institution_id) if s.institution_id else None
    base = {"id": str(s.id), "display_name": s.display_name, "groups": guardian_groups(db, s),
            "institution": inst.name if inst else None, "consent": g.consent_at is not None,
            "receives_grades": g.receives_grades}
    if g.consent_at is None or not g.receives_grades:
        return {**base, "grades": [], "max": None, "pass_mark": None, "class_average": False}
    scale = moodle.scale_of(db, s.institution_id)
    show_avg = bool(st.resolve(db, "grades.class_average", s.institution_id).value)
    grades = []
    for rec, item, crs in db.execute(
            select(m.GradeRecord, m.GradeItem, m.Course).join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
            .join(m.Course, m.Course.id == m.GradeItem.course_id).where(m.GradeRecord.student_id == s.id)
            .order_by(m.GradeRecord.graded_at.desc().nulls_last(), m.GradeRecord.created_at.desc()).limit(50)):
        avg = db.scalar(select(func.avg(m.GradeRecord.score)).where(m.GradeRecord.item_id == item.id))
        below = rec.score < scale.pass_mark
        progress = None
        if below:
            try:
                progress = moodle.plan(db, s, str(rec.id), touch=False)["progress"]
            except Exception:  # noqa: BLE001  (chapitre sans exercice jouable : pas d'avancement à montrer)
                progress = None
        grades.append({"id": str(rec.id), "name": item.name, "course": crs.label, "score": rec.score,
                       "at": rec.graded_at or rec.created_at, "below": below,
                       "class_average": round(float(avg), 1) if show_avg and avg is not None else None,
                       "remediation": None if not below else {
                           "done": rec.remediation_done_at is not None, "started": rec.seen_at is not None,
                           "progress": progress}})
    return {**base, "grades": grades, "max": scale.max, "pass_mark": scale.pass_mark, "class_average": show_avg}
