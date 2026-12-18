"""Absences et retards (espace Vie de classe).

1. Le professeur fait l'appel de sa classe pour un cours (jour + heure de début) : présent, absent ou en retard.
   Refaire l'appel du même cours corrige le précédent.
2. Les parents sont prévenus aussitôt (notification dans NEORYS + e-mail ; SMS d'absence si l'établissement l'a
   activé et qu'un opérateur est configuré). Un même état n'est annoncé qu'une fois ; une absence corrigée en
   « présent » est annoncée comme une erreur d'appel.
3. Le parent justifie l'absence ou le retard depuis son espace (motif + commentaire) : la justification est
   « en attente ».
4. La vie scolaire (droit `attendance.manage`) accepte ou refuse la justification ; les parents en sont prévenus.
   Elle peut aussi justifier elle-même (mot papier, appel téléphonique).

L'élève voit ses propres absences et retards. Rien n'est calculé ni comparé entre élèves.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.i18n.locales import user_locale
from app.i18n.messages import tr, ui_language
from app.models.attendance import ABSENCE_REASONS, ATTENDANCE_STATUSES
from app.services import notifications as notif
from app.services import sms
from app.tenancy import settings as st
from app.tenancy.permissions import has_permission

CORRECTION_DAYS = 7
"""Un professeur peut faire ou corriger un appel jusqu'à 7 jours après le cours ; la vie scolaire, sans limite."""


class AttendanceError(ValueError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- outils
def today(db: Session, institution_id: uuid.UUID | None) -> date:
    inst = db.get(m.Institution, institution_id) if institution_id else None
    return datetime.now(UTC).astimezone(notif._tz(inst)).date()


def clean_slot(slot: str) -> str:
    h, _, mi = (slot or "").strip().partition(":")
    if not (h.isdigit() and mi.isdigit() and 0 <= int(h) < 24 and 0 <= int(mi) < 60):
        raise AttendanceError("Heure de cours invalide (HH:MM).")
    return f"{int(h):02d}:{int(mi):02d}"


def is_manager(db: Session, user: m.User, institution_id: uuid.UUID | None) -> bool:
    return user.role == "admin" and has_permission(db, user, "attendance.manage", institution_id=institution_id)


def _teaches(db: Session, user: m.User, course: m.Course) -> bool:
    return course.teacher_id == user.id or db.get(m.CourseTeacher, (course.id, user.id)) is not None


def _subject(db: Session, course: m.Course) -> str:
    from app.services.releve import _subject_label

    return _subject_label(db, course)


def _group_label(db: Session, course: m.Course) -> str:
    g = db.get(m.Group, course.group_id) if course.group_id else None
    return g.label if g else ""


def _students(db: Session, course: m.Course) -> list[m.User]:
    if course.group_id is None:
        return []
    return list(db.scalars(select(m.User).join(m.GroupMember, m.GroupMember.user_id == m.User.id)
                           .where(m.GroupMember.group_id == course.group_id, m.User.role == "student",
                                  m.User.deleted_at.is_(None)).order_by(m.User.display_name)))


def _course_out(db: Session, course: m.Course) -> dict[str, Any]:
    teacher = db.get(m.User, course.teacher_id) if course.teacher_id else None
    return {"code": course.code, "label": course.label, "subject": _subject(db, course),
            "group": _group_label(db, course), "teacher": teacher.display_name if teacher else None}


# --------------------------------------------------------------------------- professeur : l'appel
def call_courses(db: Session, user: m.User) -> list[dict[str, Any]]:
    """Classes dont la personne peut faire l'appel : les siennes (professeur), toutes (vie scolaire)."""
    if user.role == "teacher":
        co = select(m.CourseTeacher.course_id).where(m.CourseTeacher.user_id == user.id)
        q = select(m.Course).where((m.Course.teacher_id == user.id) | m.Course.id.in_(co))
    elif is_manager(db, user, user.institution_id):
        q = select(m.Course).where(m.Course.institution_id == user.institution_id) if user.institution_id \
            else select(m.Course)
    else:
        raise AttendanceError("Réservé aux professeurs et à la vie scolaire.", 403)
    courses = [c for c in db.scalars(q.where(m.Course.group_id.is_not(None))) if _students(db, c)]
    return sorted((_course_out(db, c) for c in courses), key=lambda c: (c["group"], c["subject"], c["code"]))


def _course_for_call(db: Session, user: m.User, code: str) -> m.Course:
    course = db.scalar(select(m.Course).where(m.Course.code == code))
    if course is None:
        raise AttendanceError("Classe inconnue.", 404)
    if not (user.role == "teacher" and _teaches(db, user, course)) and not is_manager(db, user, course.institution_id):
        raise AttendanceError("Vous ne faites pas l'appel de cette classe.", 403)
    return course


def _check_day(db: Session, user: m.User, course: m.Course, day: date) -> None:
    now = today(db, course.institution_id)
    if day > now:
        raise AttendanceError("On ne fait pas l'appel d'un cours à venir.")
    if user.role == "teacher" and day < now - timedelta(days=CORRECTION_DAYS):
        raise AttendanceError(f"Appel trop ancien : au-delà de {CORRECTION_DAYS} jours, "
                              "seule la vie scolaire peut le corriger.", 403)


def get_call(db: Session, user: m.User, code: str, day: date, slot: str) -> dict[str, Any]:
    """Feuille d'appel : tous les élèves de la classe, avec l'état enregistré (« présent » s'il n'y a pas encore
    d'appel), et les derniers appels de la classe."""
    course = _course_for_call(db, user, code)
    slot = clean_slot(slot)
    call = db.scalar(select(m.AttendanceCall).where(m.AttendanceCall.course_id == course.id,
                                                    m.AttendanceCall.day == day, m.AttendanceCall.slot == slot))
    recs = {r.student_id: r for r in db.scalars(select(m.AttendanceRecord)
                                                .where(m.AttendanceRecord.call_id == call.id))} if call else {}
    students = []
    for s in _students(db, course):
        r = recs.get(s.id)
        students.append({"id": str(s.id), "display_name": s.display_name,
                         "status": r.status if r else "present", "late_minutes": r.late_minutes if r else None,
                         "justification": r.justification if r else "none"})
    recent = []
    for c in db.scalars(select(m.AttendanceCall).where(m.AttendanceCall.course_id == course.id)
                        .order_by(m.AttendanceCall.day.desc(), m.AttendanceCall.slot.desc()).limit(8)):
        counts = dict(db.execute(select(m.AttendanceRecord.status, func.count())
                                 .where(m.AttendanceRecord.call_id == c.id)
                                 .group_by(m.AttendanceRecord.status)).all())
        recent.append({"day": c.day, "slot": c.slot, "absent": counts.get("absent", 0),
                       "late": counts.get("late", 0)})
    return {"course": _course_out(db, course), "day": day, "slot": slot, "taken": call is not None,
            "taken_at": call.taken_at if call else None, "students": students, "recent": recent,
            "today": today(db, course.institution_id),
            "can_edit": user.role != "teacher" or day >= today(db, course.institution_id)
            - timedelta(days=CORRECTION_DAYS)}


def save_call(db: Session, user: m.User, code: str, day: date, slot: str,
              entries: list[dict[str, Any]], *, sms_sender: sms.Sender | None = None) -> dict[str, Any]:
    """Enregistre l'appel (élèves non cités : présents) et prévient les parents de ce qui a changé."""
    course = _course_for_call(db, user, code)
    slot = clean_slot(slot)
    _check_day(db, user, course, day)
    students = {s.id: s for s in _students(db, course)}
    wanted: dict[uuid.UUID, tuple[str, int | None]] = {}
    for e in entries:
        try:
            sid = uuid.UUID(str(e.get("student_id")))
        except ValueError as exc:
            raise AttendanceError("Élève inconnu.") from exc
        if sid not in students:
            raise AttendanceError("Cet élève n'est pas dans la classe.")
        status = e.get("status") or "present"
        if status not in ATTENDANCE_STATUSES:
            raise AttendanceError(f"État inconnu : {status}")
        minutes = e.get("late_minutes")
        if status == "late":
            try:
                minutes = int(minutes) if minutes not in (None, "") else None
            except (TypeError, ValueError) as exc:
                raise AttendanceError("Minutes de retard invalides.") from exc
            if minutes is not None and not 0 < minutes <= 240:
                raise AttendanceError("Minutes de retard invalides.")
        else:
            minutes = None
        wanted[sid] = (status, minutes)

    now = datetime.now(UTC)
    call = db.scalar(select(m.AttendanceCall).where(m.AttendanceCall.course_id == course.id,
                                                    m.AttendanceCall.day == day, m.AttendanceCall.slot == slot))
    if call is None:
        call = m.AttendanceCall(institution_id=course.institution_id, course_id=course.id, day=day, slot=slot,
                                taken_by=user.id, taken_at=now)
        db.add(call)
        db.flush()
    else:
        call.taken_by, call.taken_at = user.id, now
    recs = {r.student_id: r for r in db.scalars(select(m.AttendanceRecord)
                                                .where(m.AttendanceRecord.call_id == call.id))}
    notify_on = bool(st.resolve(db, "attendance.notify_parents", course.institution_id).value)
    sms_on = bool(st.resolve(db, "attendance.sms", course.institution_id).value)
    report = {"absent": 0, "late": 0, "notified": 0, "sms": 0}
    for sid, student in students.items():
        status, minutes = wanted.get(sid, ("present", None))
        r = recs.get(sid)
        if r is None:
            r = m.AttendanceRecord(institution_id=course.institution_id, call_id=call.id, student_id=sid,
                                   status=status, late_minutes=minutes, justification="none", sms_status="none")
            db.add(r)
        else:
            if r.status != status and status == "present":
                r.justification, r.reason, r.comment = "none", None, None
            r.status, r.late_minutes = status, minutes
        if status in ("absent", "late"):
            report[status] += 1
        if notify_on:
            report["notified"] += _announce(db, r, student, course, call, sms_on=sms_on, sms_sender=sms_sender,
                                            report=report)
    db.flush()
    return {**get_call(db, user, code, day, slot), "report": report}


def _params(db: Session, r: m.AttendanceRecord, student: m.User, course: m.Course,
            call: m.AttendanceCall) -> dict[str, Any]:
    return {"student": student.display_name, "course": _subject(db, course), "day": call.day.isoformat(),
            "slot": call.slot, "minutes": r.late_minutes, "record": str(r.id)}


def _announce(db: Session, r: m.AttendanceRecord, student: m.User, course: m.Course, call: m.AttendanceCall, *,
              sms_on: bool, sms_sender: sms.Sender | None, report: dict[str, int]) -> int:
    """Prévient les parents si l'état a changé depuis la dernière annonce. Renvoie le nombre de parents prévenus."""
    new = r.status if r.status in ("absent", "late") else None
    if new == r.notified_status:
        return 0
    db.flush()
    kind = f"attendance.{new}" if new else "attendance.corrected"
    params = _params(db, r, student, course, call)
    parents = notif.guardians_of(db, student)
    link = f"/vie-scolaire?enfant={student.id}"
    for parent in parents:
        notif.notify(db, parent, kind, params, link=link, student=student)
    r.notified_status = new
    if new == "absent" and sms_on and parents:
        sent = tried = False
        for parent in parents:
            if not parent.phone:
                continue
            tried = True
            locale, _ = user_locale(db, parent)
            with ui_language(locale):
                text = tr("sms.attendance.absent", **{**params, "day": fmt_day(call.day)})
            sent = sms.send(parent.phone, text, sender=sms_sender) or sent
        r.sms_status = "sent" if sent else "failed" if tried and (sms.ready() or sms_sender) else "skipped"
        report["sms"] += int(sent)
    return len(parents)


def fmt_day(d: date | str) -> str:
    from app.i18n.messages import ui_locale

    if isinstance(d, str):
        d = date.fromisoformat(d)
    return d.isoformat() if ui_locale() == "en" else d.strftime("%d/%m/%Y")


# --------------------------------------------------------------------------- élève et parent
def _item(db: Session, r: m.AttendanceRecord, call: m.AttendanceCall, course: m.Course) -> dict[str, Any]:
    return {"id": str(r.id), "day": call.day, "slot": call.slot, "subject": _subject(db, course),
            "course": course.label, "status": r.status, "late_minutes": r.late_minutes,
            "justification": r.justification, "reason": r.reason, "comment": r.comment,
            "review_comment": r.review_comment}


def history(db: Session, student: m.User, *, limit: int = 200) -> dict[str, Any]:
    """Absences et retards de l'élève, du plus récent au plus ancien, avec un décompte simple."""
    rows = db.execute(select(m.AttendanceRecord, m.AttendanceCall, m.Course)
                      .join(m.AttendanceCall, m.AttendanceCall.id == m.AttendanceRecord.call_id)
                      .join(m.Course, m.Course.id == m.AttendanceCall.course_id)
                      .where(m.AttendanceRecord.student_id == student.id,
                             m.AttendanceRecord.status.in_(("absent", "late")))
                      .order_by(m.AttendanceCall.day.desc(), m.AttendanceCall.slot.desc()).limit(limit)).all()
    items = [_item(db, r, c, crs) for r, c, crs in rows]
    summary = {"absences": sum(i["status"] == "absent" for i in items),
               "lates": sum(i["status"] == "late" for i in items),
               "to_justify": sum(i["justification"] in ("none", "refused") for i in items),
               "pending": sum(i["justification"] == "pending" for i in items)}
    return {"items": items, "summary": summary, "reasons": list(ABSENCE_REASONS)}


def child_history(db: Session, parent: m.User, student_id: uuid.UUID) -> dict[str, Any]:
    from app.services import guardians as gd

    g, s = gd.link_for(db, parent, student_id)
    if g.consent_at is None:
        raise AttendanceError("Vie scolaire non disponible : l'accord de suivi n'est pas encore donné.", 403)
    return {"id": str(s.id), "display_name": s.display_name, "groups": gd.guardian_groups(db, s),
            **history(db, s)}


def _record_with(db: Session, record_id: uuid.UUID) -> tuple[m.AttendanceRecord, m.AttendanceCall, m.Course]:
    r = db.get(m.AttendanceRecord, record_id)
    if r is None:
        raise AttendanceError("Absence inconnue.", 404)
    call = db.get(m.AttendanceCall, r.call_id)
    return r, call, db.get(m.Course, call.course_id)


def justify(db: Session, parent: m.User, record_id: uuid.UUID, reason: str, comment: str | None) -> dict[str, Any]:
    """Le parent donne le motif : la justification attend la décision de la vie scolaire."""
    from app.services import guardians as gd

    r, call, course = _record_with(db, record_id)
    try:
        g, s = gd.link_for(db, parent, r.student_id)
    except gd.GuardianError as exc:
        raise AttendanceError("Absence inconnue.", 404) from exc
    if g.consent_at is None:
        raise AttendanceError("L'accord de suivi n'est pas encore donné.", 403)
    if r.status == "present":
        raise AttendanceError("Rien à justifier : l'élève est noté présent.")
    if r.justification == "accepted":
        raise AttendanceError("Cette absence est déjà justifiée.")
    if reason not in ABSENCE_REASONS:
        raise AttendanceError(f"Motif inconnu : {reason}")
    r.justification, r.reason = "pending", reason
    r.comment = (comment or "").strip()[:1000] or None
    r.justified_by, r.justified_at = parent.id, datetime.now(UTC)
    r.reviewed_by = r.reviewed_at = r.review_comment = None
    db.add(m.AuditLog(actor=f"user:{parent.id}", action="attendance.justify", object_type="attendance_record",
                      object_id=r.id))
    db.flush()
    return _item(db, r, call, course)


# --------------------------------------------------------------------------- vie scolaire
def _student_row(db: Session, r: m.AttendanceRecord, call: m.AttendanceCall, course: m.Course) -> dict[str, Any]:
    s = db.get(m.User, r.student_id)
    by = db.get(m.User, r.justified_by) if r.justified_by else None
    return {**_item(db, r, call, course), "student_id": str(r.student_id),
            "student": s.display_name if s else "?", "group": _group_label(db, course),
            "justified_by": by.display_name if by else None, "justified_at": r.justified_at}


def school_overview(db: Session, user: m.User, institution_id: uuid.UUID, day: date) -> dict[str, Any]:
    """Pour la vie scolaire : absences et retards du jour, justifications en attente, classes sans appel."""
    if not is_manager(db, user, institution_id):
        raise AttendanceError("Droit requis : attendance.manage", 403)
    base = (select(m.AttendanceRecord, m.AttendanceCall, m.Course)
            .join(m.AttendanceCall, m.AttendanceCall.id == m.AttendanceRecord.call_id)
            .join(m.Course, m.Course.id == m.AttendanceCall.course_id)
            .where(m.AttendanceRecord.institution_id == institution_id,
                   m.AttendanceRecord.status.in_(("absent", "late"))))
    of_day = [_student_row(db, *row) for row in db.execute(
        base.where(m.AttendanceCall.day == day).order_by(m.AttendanceCall.slot, m.Course.code))]
    pending = [_student_row(db, *row) for row in db.execute(
        base.where(m.AttendanceRecord.justification == "pending")
        .order_by(m.AttendanceRecord.justified_at).limit(200))]
    calls = db.scalar(select(func.count()).select_from(m.AttendanceCall)
                      .where(m.AttendanceCall.institution_id == institution_id, m.AttendanceCall.day == day)) or 0
    return {"day": day, "today": today(db, institution_id), "calls": calls, "of_day": of_day, "pending": pending,
            "reasons": list(ABSENCE_REASONS)}


def review(db: Session, user: m.User, record_id: uuid.UUID, decision: str, comment: str | None,
           reason: str | None = None) -> dict[str, Any]:
    """Décision de la vie scolaire : justification acceptée ou refusée. Elle peut aussi justifier directement
    (motif donné sur papier ou par téléphone). Les parents sont prévenus."""
    r, call, course = _record_with(db, record_id)
    if not is_manager(db, user, r.institution_id):
        raise AttendanceError("Droit requis : attendance.manage", 403)
    if decision not in ("accepted", "refused"):
        raise AttendanceError("Décision inconnue.")
    if r.status == "present":
        raise AttendanceError("Rien à justifier : l'élève est noté présent.")
    if reason is not None:
        if reason not in ABSENCE_REASONS:
            raise AttendanceError(f"Motif inconnu : {reason}")
        r.reason = reason
    r.justification = decision
    r.review_comment = (comment or "").strip()[:1000] or None
    r.reviewed_by, r.reviewed_at = user.id, datetime.now(UTC)
    db.add(m.AuditLog(actor=f"user:{user.id}", action=f"attendance.{decision}", object_type="attendance_record",
                      object_id=r.id))
    student = db.get(m.User, r.student_id)
    if student is not None and st.resolve(db, "attendance.notify_parents", r.institution_id).value:
        params = {**_params(db, r, student, course, call), "status": r.status, "decision": decision,
                  "comment": r.review_comment or ""}
        for parent in notif.guardians_of(db, student):
            notif.notify(db, parent, "attendance.reviewed", params, link=f"/vie-scolaire?enfant={student.id}",
                         student=student)
    db.flush()
    return _student_row(db, r, call, course)
