"""Organisation : établissements, utilisateurs, classes, cours (docs/02 §3.1)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

ROLES = ("admin", "teacher", "student")


class Institution(Base, Timestamped):
    """2. Établissement."""

    __tablename__ = "institution"
    __table_args__ = (enum_check("type", ("college", "lycee", "other")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(16), default="college")
    country: Mapped[str] = mapped_column(String(2), default="FR")
    uai: Mapped[str | None] = mapped_column(String(16), unique=True)
    """Code UAI (ex-RNE) : c'est lui que l'ENT transmet. Un établissement sans UAI n'accepte pas la connexion ENT."""
    settings: Mapped[dict[str, Any] | None]


class User(Base, Timestamped):
    """1. Utilisateur et rôle.

    `username` et `password_hash` complètent le modèle de docs/02 pour l'authentification simple
    du PoC. Aucun e-mail n'est stocké pour les élèves.
    """

    __tablename__ = "app_user"
    __table_args__ = (enum_check("role", ROLES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str | None] = mapped_column(String(64), unique=True)
    institution_id: Mapped[uuid.UUID | None] = fk("institution.id", nullable=True)
    role: Mapped[str] = mapped_column(String(16))
    display_name: Mapped[str] = mapped_column(String(200))
    pseudonym: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(320))
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExternalIdentity(Base, Timestamped):
    """Lien entre un compte NEORYS et l'identifiant opaque reçu de l'ENT (IDO du GAR, ou `sub` Keycloak).

    Seul cet identifiant relie les deux mondes : ni e-mail, ni date de naissance, ni identifiant national.
    """

    __tablename__ = "external_identity"
    __table_args__ = (UniqueConstraint("provider", "subject", name="uq_external_identity_provider_subject"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(255))
    user_id: Mapped[uuid.UUID] = fk("app_user.id", ondelete="CASCADE")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Group(Base, Timestamped):
    """Classe."""

    __tablename__ = "student_group"
    __table_args__ = (UniqueConstraint("institution_id", "ent_code", name="uq_student_group_ent_code"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    label: Mapped[str] = mapped_column(String(200))
    teacher_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    ent_code: Mapped[str | None] = mapped_column(String(64))
    """Code de la classe dans l'ENT (attribut DIV) : les élèves y sont inscrits à leur connexion."""
    members: Mapped[list[GroupMember]] = relationship(cascade="all, delete-orphan")


class GroupMember(Base):
    __tablename__ = "group_member"
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_group.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)


class Course(Base, Timestamped):
    """3. Cours d'une discipline pour un groupe."""

    __tablename__ = "course"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    discipline: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200))
    group_id: Mapped[uuid.UUID | None] = fk("student_group.id", nullable=True, ondelete="SET NULL")
    teacher_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")


class CoursePack(Base):
    """Packs utilisés par un cours, avec la version du pack."""

    __tablename__ = "course_pack"
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    pack_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chapter_pack.id", ondelete="CASCADE"), primary_key=True)
    pack_version: Mapped[str] = mapped_column(String(32))


class LearningSession(Base, Timestamped):
    """Séance d'un cours."""

    __tablename__ = "learning_session"
    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_learning_session_course_code"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    course_id: Mapped[uuid.UUID] = fk("course.id")
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200))
    date: Mapped[date | None] = mapped_column(Date)
