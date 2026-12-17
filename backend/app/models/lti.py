"""Moodle (et toute plateforme LTI 1.3) : bouton « Mon tuteur », notes lues par NEORYS, remédiation (docs/21-moodle.md).

  - `LtiPlatform` : une plateforme déclarée par le Responsable (une fois pour tout l'établissement).
  - `GradeItem` : un contrôle noté dans la plateforme (élément du carnet de notes), rattaché à un cours NEORYS,
    avec les compétences qu'il évalue : déduites automatiquement, corrigeables par le prof (sans obligation).
  - `GradeRecord` : la note d'un élève à ce contrôle, ramenée sur 20, et le suivi de l'accompagnement
    (message envoyé dans la plateforme, carte vue par l'élève).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

COMPETENCY_SOURCES = ("auto", "teacher")


class LtiPlatform(Base, Timestamped):
    __tablename__ = "lti_platform"
    __table_args__ = (UniqueConstraint("issuer", "client_id", name="uq_lti_platform_issuer_client"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    name: Mapped[str] = mapped_column(String(200), default="Moodle")
    issuer: Mapped[str] = mapped_column(String(500))
    """« Platform ID » de Moodle : son adresse (ex. https://moodle.lycee.fr)."""
    client_id: Mapped[str] = mapped_column(String(255))
    deployment_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    auth_login_url: Mapped[str] = mapped_column(String(500))
    jwks_url: Mapped[str] = mapped_column(String(500), default="")
    jwks: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """Clés publiques recopiées (plateforme sans adresse de clés joignable, simulateur)."""
    tool_url: Mapped[str] = mapped_column(String(500), default="")
    """Adresse de NEORYS vue par les navigateurs (ex. https://neorys.lycee.fr) : celle déclarée dans Moodle."""
    ws_url: Mapped[str] = mapped_column(String(500), default="")
    """Adresse des services web de Moodle (…/webservice/rest/server.php) : lecture des notes, messages."""
    ws_token: Mapped[str] = mapped_column(Text, default="")
    """Jeton du compte de service NEORYS dans Moodle ; jamais renvoyé par l'API."""
    send_messages: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class GradeItem(Base, Timestamped):
    __tablename__ = "grade_item"
    __table_args__ = (UniqueConstraint("platform_id", "external_id", name="uq_grade_item_platform_external"),
                      enum_check("competencies_source", COMPETENCY_SOURCES))
    id: Mapped[uuid.UUID] = uuid_pk()
    platform_id: Mapped[uuid.UUID] = fk("lti_platform.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(300))
    competencies: Mapped[list[str]] = mapped_column(JSONB, default=list)
    """Codes des compétences évaluées (au plus 3)."""
    competencies_source: Mapped[str] = mapped_column(String(16), default="auto")
    competencies_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)


class GradeRecord(Base, Timestamped):
    __tablename__ = "grade_record"
    __table_args__ = (UniqueConstraint("item_id", "student_id", name="uq_grade_record_item_student"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    item_id: Mapped[uuid.UUID] = fk("grade_item.id")
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    score: Mapped[float] = mapped_column(Float)
    """Note ramenée sur le barème du pays (sur 20 en France)."""
    raw: Mapped[str] = mapped_column(String(64), default="")
    """Note telle que lue dans la plateforme (ex. « 7 / 20 »)."""
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remediation_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
