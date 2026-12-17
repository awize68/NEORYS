"""Bibliothèque d'annales par pays : « Préparer le Brevet / le Bac » (lot S10, docs/20-annales.md).

  - `ExamPaper` : un sujet officiel (pays, examen, matière, année), son fichier, sa source et sa licence.
    Il est COMMUN à tous les élèves du niveau d'examen du pays, quels que soient leur classe ou leur prof.
  - `ExamQuestion` : une question du sujet et son accompagnement (méthode, indices, corrigé pas à pas,
    erreurs fréquentes, astuces), préparé par un LLM distant puis relu et validé par un enseignant.
  - `ExamAttempt` : le travail d'un élève sur un sujet, en entraînement ou en examen blanc chronométré.

Statuts d'un sujet : `imported` (fichier lu) → `preparing` (le LLM rédige) → `review` (à relire) →
`published` (visible des élèves) ; `failed` si la préparation a échoué, `archived` s'il est retiré.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, enum_check, fk, uuid_pk
from app.models.referential import EMBEDDING_DIM

PAPER_STATUSES = ("imported", "preparing", "review", "published", "failed", "archived")
ANSWER_KINDS = ("value", "expression", "open")
ATTEMPT_MODES = ("practice", "mock")


class ExamPaper(Base, Timestamped):
    __tablename__ = "exam_paper"
    __table_args__ = (enum_check("status", PAPER_STATUSES),
                      UniqueConstraint("country_pack", "sha256", name="uq_exam_paper_file"))
    id: Mapped[uuid.UUID] = uuid_pk()
    country_pack: Mapped[str] = mapped_column(String(32), index=True)
    exam: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(64))
    year: Mapped[int] = mapped_column(Integer)
    session: Mapped[str | None] = mapped_column(String(120))
    """Centre ou série du sujet (« Métropole, juin », « Amérique du Nord »…)."""
    title: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(String(8), default="fr")
    duration_min: Mapped[int] = mapped_column(Integer)
    points: Mapped[float] = mapped_column(Float)
    source_code: Mapped[str] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str] = mapped_column(Text)
    licence_checked_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    """Enseignant ou administrateur qui a vérifié que la licence permet la réutilisation (obligatoire pour publier)."""
    filename: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    blocks: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    """Texte du sujet en blocs (`b001`…), lu sans IA."""
    status: Mapped[str] = mapped_column(String(16), default="imported")
    error_message: Mapped[str | None] = mapped_column(Text)
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_call.id", nullable=True, ondelete="SET NULL")
    created_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    published_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExamQuestion(Base, Timestamped):
    __tablename__ = "exam_question"
    __table_args__ = (enum_check("answer_kind", ANSWER_KINDS), UniqueConstraint("paper_id", "number"))
    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = fk("exam_paper.id", ondelete="CASCADE")
    position: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(32))
    """« 1 », « 2.a », « Ex3-Q2 »…"""
    exercise: Mapped[str | None] = mapped_column(Text)
    """Titre et contexte commun de l'exercice (données, figure décrite) ; répété pour chaque question."""
    statement: Mapped[str] = mapped_column(Text)
    points: Mapped[float | None] = mapped_column(Float)
    answer_kind: Mapped[str] = mapped_column(String(16), default="open")
    expected: Mapped[str | None] = mapped_column(Text)
    """Réponse finale attendue (`value`, `expression`) : comparée par SymPy, jamais par le LLM."""
    prep: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Accompagnement : method, hints[], solution[], mistakes[{answer, feedback}], tips[], skills[], criteria[]."""
    validated_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    """Plongement de la question et de sa méthode : questions semblables d'autres annales (RAG local)."""


class ExamAttempt(Base, Timestamped):
    __tablename__ = "exam_attempt"
    __table_args__ = (enum_check("mode", ATTEMPT_MODES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    paper_id: Mapped[uuid.UUID] = fk("exam_paper.id", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("app_user.id", ondelete="CASCADE")
    mode: Mapped[str] = mapped_column(String(16), default="practice")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Par question : answer, result (correct | incorrect | open), mistake, help (niveau atteint), self_points."""
    score: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
