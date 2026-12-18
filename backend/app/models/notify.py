"""Notifications (espace Vie de classe, lot VC1) : dans l'application, puis par e-mail.

Une notification naît d'un événement (note publiée, compte créé...) ; elle est toujours visible dans l'application.
L'e-mail part ensuite, sauf si la personne l'a coupé pour ce type d'événement, et jamais pendant les heures calmes
de l'établissement (`deliver_after`).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

NOTIFICATION_KINDS = ("grade.published", "account.created", "remediation.done", "info",
                      "attendance.absent", "attendance.late", "attendance.corrected", "attendance.reviewed")
EMAIL_STATUSES = ("none", "pending", "sent", "skipped", "failed")


class Notification(Base, Timestamped):
    __tablename__ = "notification"
    __table_args__ = (enum_check("kind", NOTIFICATION_KINDS), enum_check("email_status", EMAIL_STATUSES))
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = fk("app_user.id")
    institution_id: Mapped[uuid.UUID | None] = fk("institution.id", nullable=True)
    kind: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    """Valeurs du texte ; le texte lui-même est produit dans la langue du destinataire, à l'affichage et à l'envoi."""
    link: Mapped[str] = mapped_column(String(300), default="")
    student_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, index=False)
    """Élève concerné (pour un parent : lequel de ses enfants)."""
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_status: Mapped[str] = mapped_column(String(16), default="none")
    deliver_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_error: Mapped[str | None] = mapped_column(Text)


class NotificationPref(Base):
    """Choix d'une personne : recevoir ou non l'e-mail d'un type d'événement (par défaut : oui)."""

    __tablename__ = "notification_pref"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[bool] = mapped_column(Boolean, default=True)
