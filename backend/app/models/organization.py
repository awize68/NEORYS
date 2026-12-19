"""Organisation : établissements, utilisateurs, classes, cours (docs/02 §3.1)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

ROLES = ("admin", "teacher", "student", "parent")
"""Rôle principal du compte (écrans et contrôles historiques). Les droits fins viennent de `role_assignment`.
`parent` : responsable d'un ou plusieurs élèves (espace Vie de classe), relié par `guardianship`."""
GUARDIAN_RELATIONS = ("mother", "father", "guardian", "other")

SCOPE_TYPES = ("platform", "country", "organization", "institution", "group", "course")
SCHOOL_YEAR_STATUSES = ("planned", "active", "archived")


class Country(Base, Timestamped):
    """Pays : porte le pack pays actif et le profil légal (document de référence v1.3, 20.4).

    Aucune règle propre à un pays n'est écrite dans le code : elle vient du pack pays ou des réglages."""

    __tablename__ = "country"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    """Code ISO 3166-1 alpha-2."""
    name: Mapped[str] = mapped_column(String(100))
    default_locale: Mapped[str] = mapped_column(String(16), default="en")
    pack_code: Mapped[str | None] = mapped_column(String(100))
    """Pack pays actif ; vide : pack générique (niveaux CITE 0 à 8, barème en pourcentage)."""
    pack_version: Mapped[str | None] = mapped_column(String(32))
    legal_profile: Mapped[dict[str, Any] | None]


class Organization(Base, Timestamped):
    """Ministère, région, réseau d'écoles, ONG... ; peut contenir d'autres organisations (`parent_id`)."""

    __tablename__ = "organization"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(32), default="network")
    """Libre : ministry, region, network, ngo, standalone..."""
    country_code: Mapped[str | None] = mapped_column(ForeignKey("country.code", ondelete="RESTRICT"), index=True)
    """Vide pour un réseau présent dans plusieurs pays."""
    parent_id: Mapped[uuid.UUID | None] = fk("organization.id", nullable=True, ondelete="RESTRICT")


class Institution(Base, Timestamped):
    """2. Établissement : école, collège, lycée, centre de formation, université."""

    __tablename__ = "institution"
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(32), default="school")
    """Type défini par le pack pays (ex. college, lycee, primary, university) ; aucune liste figée dans le code."""
    country: Mapped[str] = mapped_column(ForeignKey("country.code", ondelete="RESTRICT"), index=True)
    organization_id: Mapped[uuid.UUID] = fk("organization.id", ondelete="RESTRICT")
    timezone: Mapped[str | None] = mapped_column(String(64))


class SchoolYear(Base, Timestamped):
    """Année scolaire ou universitaire d'un établissement ; ses périodes viennent du pack pays, ajustables."""

    __tablename__ = "school_year"
    __table_args__ = (UniqueConstraint("institution_id", "code", name="uq_school_year_institution_code"),
                      enum_check("status", SCHOOL_YEAR_STATUSES))
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    code: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(100))
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    periods: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="active")


class ExternalRef(Base, Timestamped):
    """Identifiant d'un objet NEORYS dans un système extérieur : UAI, code de classe de l'ENT, code national,
    identifiant RosarioSIS ou OneRoster... Ajouter un système n'exige aucune migration.

    `scope_id` borne l'unicité quand le code n'est unique que dans un établissement (code de classe)."""

    __tablename__ = "external_ref"
    __table_args__ = (UniqueConstraint("system", "object_type", "scope_id", "value", name="uq_external_ref_value",
                                       postgresql_nulls_not_distinct=True),
                      UniqueConstraint("system", "object_type", "object_id", name="uq_external_ref_object"))
    id: Mapped[uuid.UUID] = uuid_pk()
    system: Mapped[str] = mapped_column(String(64))
    object_type: Mapped[str] = mapped_column(String(32))
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    scope_id: Mapped[uuid.UUID | None] = mapped_column()
    value: Mapped[str] = mapped_column(String(255))


class RoleAssignment(Base, Timestamped):
    """Rôle attribué sur un périmètre (plateforme, pays, organisation, établissement, classe, cours).

    `scope_key` : vide pour la plateforme, code pays, ou identifiant (UUID) de l'objet."""

    __tablename__ = "role_assignment"
    __table_args__ = (UniqueConstraint("user_id", "role", "scope_type", "scope_key", name="uq_role_assignment"),
                      enum_check("scope_type", SCOPE_TYPES))
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = fk("app_user.id")
    role: Mapped[str] = mapped_column(String(32))
    scope_type: Mapped[str] = mapped_column(String(16))
    scope_key: Mapped[str] = mapped_column(String(64), default="")
    granted_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)


class Setting(Base):
    """Réglage posé à un niveau de la cascade plateforme → pays → organisation → établissement → classe.
    `locked` interdit aux niveaux inférieurs de le remplacer (app/tenancy/settings.py)."""

    __tablename__ = "setting"
    __table_args__ = (UniqueConstraint("scope_type", "scope_key", "key", name="uq_setting_scope_key"),
                      enum_check("scope_type", SCOPE_TYPES))
    id: Mapped[uuid.UUID] = uuid_pk()
    scope_type: Mapped[str] = mapped_column(String(16))
    scope_key: Mapped[str] = mapped_column(String(64), default="")
    key: Mapped[str] = mapped_column(String(100))
    value: Mapped[Any] = mapped_column(JSONB)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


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
    locale: Mapped[str | None] = mapped_column(String(16))
    """Langue d'interface choisie par la personne (None : celle de l'établissement, réglage `locale.ui`)."""
    phone: Mapped[str | None] = mapped_column(String(32))
    """Téléphone, demandé aux parents seulement (joindre la famille, SMS). Jamais demandé à un élève."""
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
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    label: Mapped[str] = mapped_column(String(200))
    teacher_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    school_year_id: Mapped[uuid.UUID | None] = fk("school_year.id", nullable=True, ondelete="RESTRICT")
    level: Mapped[str | None] = mapped_column(String(32))
    """Code de niveau de la structure scolaire du pack pays (ex. « 3e », « JSS3 », « L1 »)."""
    members: Mapped[list[GroupMember]] = relationship(cascade="all, delete-orphan")


class GroupMember(Base):
    __tablename__ = "group_member"
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_group.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)


class Guardianship(Base, Timestamped):
    """Lien entre un parent (compte `parent`) et un élève. Un parent a un seul compte pour tous ses enfants."""

    __tablename__ = "guardianship"
    __table_args__ = (UniqueConstraint("guardian_id", "student_id", name="uq_guardianship_guardian_student"),
                      enum_check("relation", GUARDIAN_RELATIONS))
    id: Mapped[uuid.UUID] = uuid_pk()
    guardian_id: Mapped[uuid.UUID] = fk("app_user.id")
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    """Établissement de l'élève : la ligne est cloisonnée avec lui (RLS)."""
    relation: Mapped[str] = mapped_column(String(16), default="guardian")
    legal: Mapped[bool] = mapped_column(Boolean, default=True)
    """Responsable légal (reçoit les informations officielles)."""
    receives_grades: Mapped[bool] = mapped_column(Boolean, default=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Charte acceptée et consentement donné pour l'enfant, à la première connexion du parent."""
    created_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)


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
    plan_id: Mapped[uuid.UUID | None] = fk("teaching_plan.id", nullable=True, ondelete="SET NULL")
    """Progression partagée avec les autres classes du même niveau et de la même matière de l'enseignant."""


class TeachingPlan(Base, Timestamped):
    """Progression d'un enseignant pour un niveau et une matière : ses sous-dossiers et ses chapitres, dans son
    ordre. Toutes ses classes de ce niveau dans cette matière la partagent, quelle que soit leur année ; chaque
    chapitre est publié classe par classe (`course_pack.status`). Clé : établissement, niveau, matière, enseignant
    principal (`owner_id`, None pour les dossiers pas encore confiés). `school_year_id` : année de création."""

    __tablename__ = "teaching_plan"
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    school_year_id: Mapped[uuid.UUID | None] = fk("school_year.id", nullable=True, ondelete="SET NULL")
    level: Mapped[str | None] = mapped_column(String(32))
    discipline: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")


class CourseTeacher(Base):
    """Enseignants d'un cours (co-enseignement). `course.teacher_id` reste l'enseignant principal."""

    __tablename__ = "course_teacher"
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True,
                                               index=True)
    role: Mapped[str] = mapped_column(String(16), default="main")


CHAPTER_STATUSES = ("draft", "to_validate", "published")


class PlanSection(Base):
    """Sous-dossier d'une progression (ex. « Physique » et « Chimie » dans Physique-chimie), créé et géré par
    l'enseignant. Un seul niveau : la matière, puis ses sous-dossiers, puis les chapitres."""

    __tablename__ = "plan_section"
    __table_args__ = (UniqueConstraint("plan_id", "title", name="uq_plan_section_title"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teaching_plan.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)


class PlanChapter(Base):
    """Chapitre d'une progression : sa place et son sous-dossier, communs à toutes les classes de la progression."""

    __tablename__ = "plan_chapter"
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teaching_plan.id", ondelete="CASCADE"), primary_key=True)
    pack_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chapter_pack.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_section.id", ondelete="RESTRICT"))
    """None : à la racine de la matière. Un sous-dossier qui contient des chapitres ne peut pas être supprimé."""


class CoursePack(Base):
    """État d'un chapitre pour UNE classe : brouillon, à valider, publié. L'élève ne voit que les chapitres publiés
    pour sa classe. L'ordre et le sous-dossier viennent de la progression (`plan_chapter`)."""

    __tablename__ = "course_pack"
    __table_args__ = (enum_check("status", CHAPTER_STATUSES),)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    pack_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chapter_pack.id", ondelete="CASCADE"), primary_key=True)
    pack_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LearningSession(Base, Timestamped):
    """Séance d'un cours."""

    __tablename__ = "learning_session"
    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_learning_session_course_code"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    course_id: Mapped[uuid.UUID] = fk("course.id")
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200))
    date: Mapped[date | None] = mapped_column(Date)
