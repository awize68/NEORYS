"""Contrôles préparés avec NEORYS et passés dans Moodle (docs/29-controles-moodle.md).

  - `ClassTest` : un contrôle proposé par NEORYS, modifié puis validé par le professeur. La version validée est
    figée : c'est elle qui sert à reconnaître les questions et à analyser les résultats lus dans Moodle.
  - `ClassTestResult` : le résultat d'un élève à une question, lu dans la correction du test Moodle. Chaque
    résultat devient une trace d'apprentissage « réponse finale seule » (`event_id`), analysée par le moteur
    comme un exercice : preuve sur la compétence, erreur type quand le mauvais choix en est une.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk

CLASS_TEST_STATUSES = ("draft", "validated")


class ClassTest(Base, Timestamped):
    __tablename__ = "class_test"
    __table_args__ = (enum_check("status", CLASS_TEST_STATUSES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    pack_id: Mapped[uuid.UUID] = fk("chapter_pack.id")
    ref: Mapped[str] = mapped_column(String(16), unique=True)
    """Repère court (« NX7K2 ») écrit dans chaque question exportée : « Réf. NX7K2-Q3 · C2 »."""
    title: Mapped[str] = mapped_column(String(300))
    competencies: Mapped[list[str]] = mapped_column(JSONB, default=list)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    """Questions dans l'ordre : activité du pack, compétence, points, énoncé, bonne réponse, choix proposés
    (chacun avec l'erreur type qu'il trahit) et raison de la proposition."""
    status: Mapped[str] = mapped_column(String(16), default="draft")
    created_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)
    moodle_quiz_id: Mapped[str | None] = mapped_column(String(64))
    """Test Moodle reconnu à la lecture des résultats (le premier dont la correction porte ce repère)."""
    moodle_quiz_name: Mapped[str | None] = mapped_column(String(300))
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClassTestResult(Base, Timestamped):
    __tablename__ = "class_test_result"
    __table_args__ = (UniqueConstraint("test_id", "student_id", "attempt", "question",
                                       name="uq_class_test_result_attempt_question"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = fk("institution.id")
    test_id: Mapped[uuid.UUID] = fk("class_test.id")
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    attempt: Mapped[str] = mapped_column(String(64))
    """Identifiant de la tentative Moodle (une tentative relue ne crée rien de nouveau)."""
    question: Mapped[str] = mapped_column(String(32))
    """Repère de la question (« Q3 »)."""
    competency: Mapped[str] = mapped_column(String(32))
    fraction: Mapped[float | None] = mapped_column(Float)
    """Points obtenus / points possibles (None : question pas encore notée, à corriger à la main dans Moodle)."""
    choice: Mapped[str | None] = mapped_column(String(200))
    """Réponse choisie au QCM, telle que proposée par NEORYS (aucun texte libre de l'élève n'est gardé)."""
    misconception: Mapped[str | None] = mapped_column(String(32))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    event_id: Mapped[uuid.UUID | None] = fk("learning_event.id", nullable=True, ondelete="SET NULL", index=False)
