"""Démo des absences et retards : quelques appels de la 3e A ces derniers jours, sans rien effacer.

`python -m app.cli demo-absences` (après `demo-parents`, pour que les parents reçoivent les notifications).
- Inès : absente lundi dernier (justifiée par sa mère, en attente de la vie scolaire) et absente hier (à justifier).
- Tom : en retard de 10 minutes hier.
- Sami : absent il y a trois jours, justification acceptée par la vie scolaire.
Aucun SMS n'est envoyé.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.services import attendance as att

COURSE = "CRS-MATH-3A"


def _user(db: Session, username: str) -> m.User:
    u = db.scalar(select(m.User).where(m.User.username == username))
    if u is None:
        raise LookupError(f"Compte « {username} » introuvable : lancez d'abord `seed-demo` et `demo-parents`.")
    return u


def _record(db: Session, course: m.Course, day, slot: str, student: m.User) -> m.AttendanceRecord:  # noqa: ANN001
    call = db.scalar(select(m.AttendanceCall).where(m.AttendanceCall.course_id == course.id,
                                                    m.AttendanceCall.day == day, m.AttendanceCall.slot == slot))
    return db.scalar(select(m.AttendanceRecord).where(m.AttendanceRecord.call_id == call.id,
                                                      m.AttendanceRecord.student_id == student.id))


def add(db: Session) -> list[str]:
    teacher, admin = _user(db, "martin"), _user(db, "admin")
    ines, tom, sami = _user(db, "ines"), _user(db, "tom"), _user(db, "sami")
    course = db.scalar(select(m.Course).where(m.Course.code == COURSE))
    if course is None:
        raise LookupError(f"Cours {COURSE} introuvable : lancez d'abord `seed-demo`.")
    today = att.today(db, course.institution_id)
    d1, d3, d4 = today - timedelta(days=1), today - timedelta(days=3), today - timedelta(days=4)
    no_sms = lambda to, text: None  # noqa: E731
    att.save_call(db, teacher, COURSE, d4, "08:00", [{"student_id": str(ines.id), "status": "absent"}],
                  sms_sender=no_sms)
    att.save_call(db, teacher, COURSE, d3, "10:00", [{"student_id": str(sami.id), "status": "absent"}],
                  sms_sender=no_sms)
    att.save_call(db, teacher, COURSE, d1, "08:00", [
        {"student_id": str(ines.id), "status": "absent"},
        {"student_id": str(tom.id), "status": "late", "late_minutes": 10}], sms_sender=no_sms)
    out = [f"Appels de {COURSE} : {d4}, {d3}, {d1}"]

    mother = db.scalar(select(m.User).where(m.User.username == "samira.benali@exemple.ma"))
    r = _record(db, course, d4, "08:00", ines)
    if mother is not None and r.justification == "none":
        att.justify(db, mother, r.id, "illness", "Fièvre, elle est restée à la maison.")
        out.append("Absence d'Inès justifiée par sa mère (en attente de la vie scolaire)")
    r = _record(db, course, d3, "10:00", sami)
    if r.justification != "accepted":
        att.review(db, admin, r.id, "accepted", "Mot des parents reçu.", reason="medical")
        out.append("Absence de Sami justifiée par la vie scolaire")
    return out
