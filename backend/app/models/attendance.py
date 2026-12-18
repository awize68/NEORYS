"""Absences et retards (espace Vie de classe) : l'appel fait par le professeur, la justification par le parent,
la décision de la vie scolaire."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

ATTENDANCE_STATUSES = ("present", "absent", "late")
JUSTIFICATION_STATUSES = ("none", "pending", "accepted", "refused")
ABSENCE_REASONS = ("illness", "medical", "family", "transport", "other")
SMS_STATUSES = ("none", "sent", "failed", "skipped")


class AttendanceCall(Base, Timestamped):
    """Un appel : une classe (cours), un jour, une heure de début. Refaire l'appel corrige le précédent."""

    __tablename__ = "attendance_call"
    __table_args__ = (UniqueConstraint("course_id", "day", "slot", name="uq_attendance_call_course_day_slot"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    day: Mapped[date] = mapped_column(Date)
    slot: Mapped[str] = mapped_column(String(5))
    """Heure de début du cours, « HH:MM », à l'heure de l'établissement."""
    taken_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AttendanceRecord(Base, Timestamped):
    __tablename__ = "attendance_record"
    __table_args__ = (UniqueConstraint("call_id", "student_id", name="uq_attendance_record_call_student"),
                      enum_check("status", ATTENDANCE_STATUSES),
                      enum_check("justification", JUSTIFICATION_STATUSES),
                      enum_check("sms_status", SMS_STATUSES))
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    call_id: Mapped[uuid.UUID] = fk("attendance_call.id")
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    status: Mapped[str] = mapped_column(String(8), default="present")
    late_minutes: Mapped[int | None] = mapped_column(Integer)
    notified_status: Mapped[str | None] = mapped_column(String(8))
    """Dernier état annoncé aux parents (absent ou retard) : évite de les prévenir deux fois."""
    sms_status: Mapped[str] = mapped_column(String(8), default="none")
    justification: Mapped[str] = mapped_column(String(8), default="none")
    reason: Mapped[str | None] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text)
    justified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    justified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str | None] = mapped_column(Text)
