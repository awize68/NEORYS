"""Apprentissage : traces immuables et données dérivées (docs/02 §3.4), plus exploitation (§3.5)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import PROVENANCE_TYPES, Base, Timestamped, enum_check, fk, uuid_pk

MASTERY_STATES = ("not_observed", "fragile", "in_progress", "mastered")
DIAGNOSTIC_STATUSES = ("open", "confirmed", "rejected", "resolving", "resolved", "escalated")
EVIDENCE_KINDS = (
    "final_answer_only_correct", "steps_correct", "discriminating_correct", "verification_correct",
    "misconception_detected", "unclassified_error", "final_answer_only_wrong", "teacher_observation")


class LearningEvent(Base, Timestamped):
    """11. Trace d'apprentissage, IMMUABLE : on n'efface jamais une trace, on en ajoute."""

    __tablename__ = "learning_event"
    __table_args__ = (enum_check("input_mode", ("steps", "final", "form", "figure")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str | None] = mapped_column(String(64), unique=True)
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    session_id: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    activity_id: Mapped[uuid.UUID] = fk("activity.id")
    assessment_item_id: Mapped[uuid.UUID | None] = fk("assessment_item.id", nullable=True)
    recommendation_id: Mapped[uuid.UUID | None] = fk("recommendation.id", nullable=True, ondelete="SET NULL")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    input_mode: Mapped[str] = mapped_column(String(8), default="steps")
    steps: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    final_answer: Mapped[str | None] = mapped_column(Text)
    number_line_bound: Mapped[str | None] = mapped_column(String(64))
    number_line_closed: Mapped[bool | None] = mapped_column(Boolean)
    number_line_side: Mapped[str | None] = mapped_column(String(8))
    context_answer: Mapped[int | None] = mapped_column(Integer)
    boolean_answer: Mapped[bool | None] = mapped_column(Boolean)
    form_answer: Mapped[dict[str, Any] | None]
    figure_answer: Mapped[dict[str, Any] | None]
    """Figure construite par l'élève (fenêtre « Figure »), app/figures."""
    client_meta: Mapped[dict[str, Any] | None]


class HintRequest(Base, Timestamped):
    """Indice demandé au tuteur : trace IMMUABLE, comme LearningEvent.

    Les indices d'un même essai partagent `attempt_id`, repris dans `LearningEvent.client_meta` quand
    l'élève enregistre sa réponse : la réussite est alors pondérée par l'indice le plus précis reçu.
    """

    __tablename__ = "hint_request"
    __table_args__ = (CheckConstraint("level BETWEEN 1 AND 5", name="level_range"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    session_id: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    activity_id: Mapped[uuid.UUID] = fk("activity.id")
    attempt_id: Mapped[uuid.UUID] = mapped_column(index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    steps: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    """Lignes de l'élève au moment de la demande."""
    situation: Mapped[str] = mapped_column(String(16))
    """error | stuck | number_line | context"""
    level: Mapped[int] = mapped_column(Integer)
    """1 relance, 2 où et pourquoi, 3 la règle, 4 exemple semblable, 5 solution affichée (porte de sortie)."""
    focus: Mapped[str] = mapped_column(String(64))
    ladder_id: Mapped[uuid.UUID | None] = fk("hint_ladder.id", nullable=True, ondelete="SET NULL")
    misconception_id: Mapped[uuid.UUID | None] = fk("misconception.id", nullable=True, ondelete="SET NULL")
    competency_id: Mapped[uuid.UUID | None] = fk("competency.id", nullable=True, ondelete="SET NULL")
    line: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None]
    rephrased_text: Mapped[str | None] = mapped_column(Text)
    """Reformulation par le LLM, à la demande de l'élève (le texte du pack reste la référence)."""
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_call.id", nullable=True, ondelete="SET NULL")


class XapiStatement(Base):
    """Trace au format xAPI 1.0.3, écrite en même temps que la trace d'apprentissage dont elle dérive.

    L'élève y est désigné par un pseudonyme (HMAC), jamais par son nom. C'est la matière d'un futur modèle
    appris (BKT, DKT) et ce qui part vers un LRS externe. Une ligne par trace source (`source_type`, `source_id`).
    """

    __tablename__ = "xapi_statement"
    __table_args__ = (UniqueConstraint("source_type", "source_id", name="uq_xapi_statement_source"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    """Identifiant de la déclaration xAPI (`statement.id`), déterministe : uuid5 de la trace source."""
    source_type: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[uuid.UUID] = mapped_column()
    student_id: Mapped[uuid.UUID] = fk("app_user.id", ondelete="CASCADE")
    """Pour l'effacement des données d'un élève ; n'est pas exporté."""
    actor: Mapped[str] = mapped_column(String(64), index=True)
    verb: Mapped[str] = mapped_column(String(255))
    object_id: Mapped[str] = mapped_column(String(512))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    statement: Mapped[dict[str, Any]]
    stored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    forwarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Envoi au LRS externe (NULL : pas encore envoyé)."""


class ResponseAnalysis(Base):
    """Analyse (dérivée) d'une trace par un moteur de domaine. La plus récente fait foi."""

    __tablename__ = "response_analysis"
    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = fk("learning_event.id")
    engine: Mapped[str] = mapped_column(String(100))
    engine_version: Mapped[str] = mapped_column(String(32))
    correct: Mapped[bool] = mapped_column(Boolean)
    core_correct: Mapped[bool] = mapped_column(Boolean)
    with_steps: Mapped[bool] = mapped_column(Boolean, default=False)
    rupture_line: Mapped[int | None] = mapped_column(Integer)
    misconception_id: Mapped[uuid.UUID | None] = fk("misconception.id", nullable=True, ondelete="SET NULL")
    detector_type: Mapped[str | None] = mapped_column(String(32))
    line_results: Mapped[list[bool] | None] = mapped_column(ARRAY(Boolean))
    details: Mapped[dict[str, Any] | None]
    """Ensembles de solutions par ligne, solution attendue... pour l'affichage."""
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Evidence(Base, Timestamped):
    """17. Preuve : une observation reliée à une compétence, avec son poids."""

    __tablename__ = "evidence"
    __table_args__ = (
        enum_check("kind", EVIDENCE_KINDS),
        enum_check("provenance_type", PROVENANCE_TYPES),
        CheckConstraint("polarity IN (-1, 1)", name="polarity_values"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    event_id: Mapped[uuid.UUID | None] = fk("learning_event.id", nullable=True)
    analysis_id: Mapped[uuid.UUID | None] = fk("response_analysis.id", nullable=True)
    competency_id: Mapped[uuid.UUID] = fk("competency.id")
    polarity: Mapped[int] = mapped_column(Integer)
    weight: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(32))
    misconception_id: Mapped[uuid.UUID | None] = fk("misconception.id", nullable=True, ondelete="SET NULL")
    policy_version: Mapped[int] = mapped_column(Integer)
    provenance_type: Mapped[str] = mapped_column(String(32), default="rule")
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    """Ordre chronologique de la preuve pour l'élève (la fenêtre de récence en dépend)."""
    hint_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """Indice le plus précis reçu pendant l'essai (0 = sans aide) ; le poids en tient déjà compte."""


class StudentProfile(Base):
    """10. Profil apprenant, dérivé et recalculable."""

    __tablename__ = "student_profile"
    __table_args__ = (UniqueConstraint("student_id", "course_id", "pack_id", name="uq_student_profile_scope"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    course_id: Mapped[uuid.UUID] = fk("course.id")
    pack_id: Mapped[uuid.UUID] = fk("chapter_pack.id")
    policy_version: Mapped[int] = mapped_column(Integer)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CompetencyMastery(Base):
    __tablename__ = "competency_mastery"
    __table_args__ = (enum_check("state", MASTERY_STATES),)
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_profile.id", ondelete="CASCADE"),
                                                  primary_key=True)
    competency_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("competency.id", ondelete="CASCADE"),
                                                     primary_key=True)
    state: Mapped[str] = mapped_column(String(16))
    positive_weight: Mapped[float] = mapped_column(Float, default=0)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    last_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    explanation: Mapped[str | None] = mapped_column(Text)


class CompetencyMasteryHistory(Base):
    """État de maîtrise après chaque séance, pour tracer l'évolution."""

    __tablename__ = "competency_mastery_history"
    __table_args__ = (enum_check("state", MASTERY_STATES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    profile_id: Mapped[uuid.UUID] = fk("student_profile.id")
    competency_id: Mapped[uuid.UUID] = fk("competency.id")
    session_id: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    state: Mapped[str] = mapped_column(String(16))
    positive_weight: Mapped[float] = mapped_column(Float, default=0)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    explanation: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Diagnostic(Base):
    """12. Hypothèse sur une difficulté."""

    __tablename__ = "diagnostic"
    __table_args__ = (
        enum_check("status", DIAGNOSTIC_STATUSES),
        enum_check("confidence", ("low", "medium", "high")),
        enum_check("provenance_type", PROVENANCE_TYPES),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    course_id: Mapped[uuid.UUID | None] = fk("course.id", nullable=True)
    misconception_id: Mapped[uuid.UUID | None] = fk("misconception.id", nullable=True, ondelete="SET NULL")
    free_label: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[str] = mapped_column(String(8))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    opened_in_session: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    resolving_since: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provenance_type: Mapped[str] = mapped_column(String(32), default="rule")
    teacher_note: Mapped[str | None] = mapped_column(Text)


class DiagnosticEvidence(Base):
    __tablename__ = "diagnostic_evidence"
    __table_args__ = (enum_check("stance", ("supports", "contradicts")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    diagnostic_id: Mapped[uuid.UUID] = fk("diagnostic.id")
    evidence_id: Mapped[uuid.UUID | None] = fk("evidence.id", nullable=True)
    event_id: Mapped[uuid.UUID | None] = fk("learning_event.id", nullable=True)
    stance: Mapped[str] = mapped_column(String(16))


class DiagnosticTransition(Base):
    __tablename__ = "diagnostic_transition"
    id: Mapped[uuid.UUID] = uuid_pk()
    diagnostic_id: Mapped[uuid.UUID] = fk("diagnostic.id")
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    rule_id: Mapped[str | None] = mapped_column(String(100))
    event_id: Mapped[uuid.UUID | None] = fk("learning_event.id", nullable=True)
    session_id: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)


class Recommendation(Base, Timestamped):
    """14. Décision du tuteur."""

    __tablename__ = "recommendation"
    __table_args__ = (
        enum_check("action", ("discriminating_activity", "intervention", "escalate_to_teacher", "ask_teacher")),
        enum_check("status", ("proposed", "approved", "presented", "completed", "failed", "dismissed")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = fk("app_user.id")
    diagnostic_id: Mapped[uuid.UUID | None] = fk("diagnostic.id", nullable=True)
    session_id: Mapped[uuid.UUID | None] = fk("learning_session.id", nullable=True)
    """Séance à l'issue de laquelle la décision a été prise."""
    action: Mapped[str] = mapped_column(String(32))
    intervention_id: Mapped[uuid.UUID | None] = fk("intervention.id", nullable=True, ondelete="SET NULL")
    activity_id: Mapped[uuid.UUID | None] = fk("activity.id", nullable=True, ondelete="SET NULL")
    policy_rule: Mapped[str | None] = mapped_column(String(64))
    rationale: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    outcome: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(String(64), default="rule")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Validation(Base):
    """15. Décision humaine sur un objet de contenu."""

    __tablename__ = "validation"
    __table_args__ = (enum_check("decision", ("validate", "modify", "reject", "to_review")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    object_type: Mapped[str] = mapped_column(String(64))
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    object_version: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    comment: Mapped[str | None] = mapped_column(Text)
    before: Mapped[dict[str, Any] | None]
    after: Mapped[dict[str, Any] | None]


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = uuid_pk()
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(100))
    object_type: Mapped[str | None] = mapped_column(String(64))
    object_id: Mapped[uuid.UUID | None]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    details: Mapped[dict[str, Any] | None]


class LlmCall(Base):
    """Journal des appels au LLM, référencé par provenance_detail des objets proposés par l'IA."""

    __tablename__ = "llm_call"
    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(100))
    prompt_id: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[int] = mapped_column(Integer)
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict[str, Any] | None]
    schema_valid: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[float | None] = mapped_column(Float)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PreparedRephrasing(Base, Timestamped):
    """Reformulation d'un texte d'indice du pack, PRÉPARÉE À FROID par le LLM (en lot, la nuit), puis validée
    par l'enseignant. En classe, l'élève reçoit une reformulation validée sans attendre le modèle.

    `field` : texte de l'échelle reformulé (nudge, nudge_error ou rule). `source_hash` : empreinte de ce texte
    au moment de la préparation ; si le pack change le texte, la reformulation n'est plus servie.
    """

    __tablename__ = "prepared_rephrasing"
    __table_args__ = (enum_check("status", ("proposed", "validated", "rejected")),
                      enum_check("field", ("nudge", "nudge_error", "rule")))
    id: Mapped[uuid.UUID] = uuid_pk()
    pack_id: Mapped[uuid.UUID] = fk("chapter_pack.id", ondelete="CASCADE")
    ladder_id: Mapped[uuid.UUID] = fk("hint_ladder.id", ondelete="CASCADE")
    field: Mapped[str] = mapped_column(String(16))
    source_text: Mapped[str] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[Any] | None] = mapped_column(JSONB)
    """Passages du cours fournis au modèle, et ceux qu'il dit avoir utilisés (cited)."""
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    guard: Mapped[str | None] = mapped_column(Text)
    """Raison d'un rejet automatique (garde-fou), sinon None."""
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_call.id", nullable=True, ondelete="SET NULL")
    decided_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Capsule(Base, Timestamped):
    """Capsule interactive (docs/10-capsules-interactives.md) : un parcours de quelques minutes sur UN besoin
    précis, un prérequis d'une classe antérieure ou une erreur type. Son contenu est une brique JSON, rédigée
    par l'IA à partir du cours validé (ou fournie avec le pack), vérifiée par le code, puis relue par
    l'enseignant dans « À valider ». Seule une capsule `validated` est proposée à un élève.

    Les capsules ne sont pas rattachées aux exercices : le recommandeur n'en propose une que dans les cas
    opportuns (lacune de prérequis confirmée, erreur type qui résiste à la remédiation)."""

    __tablename__ = "capsule"
    __table_args__ = (enum_check("status", ("proposed", "validated", "rejected")),
                      enum_check("target_kind", ("prerequisite", "misconception")),
                      UniqueConstraint("pack_id", "code"))
    id: Mapped[uuid.UUID] = uuid_pk()
    pack_id: Mapped[uuid.UUID] = fk("chapter_pack.id", ondelete="CASCADE")
    code: Mapped[str] = mapped_column(String(120))
    target_kind: Mapped[str] = mapped_column(String(16))
    target_code: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(Text)
    brique: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    origin: Mapped[str] = mapped_column(String(16), default="ai")
    """`ai` (préparée par le LLM) ou `pack` (fichier data/capsules/ livré avec le pack)."""
    guard: Mapped[str | None] = mapped_column(Text)
    """Problèmes trouvés par la vérification automatique (la capsule est alors rejetée d'office)."""
    sources: Mapped[list[Any] | None] = mapped_column(JSONB)
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_call.id", nullable=True, ondelete="SET NULL")
    decided_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CapsuleResult(Base, Timestamped):
    """Résultat d'un passage d'élève dans une capsule (message `capsule:resultat` du lecteur), IMMUABLE."""

    __tablename__ = "capsule_result"
    __table_args__ = (enum_check("decision", ("valide", "consolidation", "remediation")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    capsule_id: Mapped[uuid.UUID] = fk("capsule.id", ondelete="CASCADE")
    student_id: Mapped[uuid.UUID] = fk("app_user.id", ondelete="CASCADE")
    course_id: Mapped[uuid.UUID] = fk("course.id", ondelete="CASCADE")
    decision: Mapped[str] = mapped_column(String(16))
    score: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    help_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    next_review: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


ADVICE_STATUSES = ("open", "accepted", "postponed", "dismissed")


class TeacherAdvice(Base, Timestamped):
    """Conseil à l'enseignant (document de référence v1.3, 9.6) : une difficulté partagée par une part importante de
    la classe (erreur type) ou un exercice que presque tous ratent. Détecté par règles ; l'enseignant décide."""

    __tablename__ = "teacher_advice"
    __table_args__ = (enum_check("status", ADVICE_STATUSES),
                      enum_check("kind", ("misconception", "activity")))
    id: Mapped[uuid.UUID] = uuid_pk()
    course_id: Mapped[uuid.UUID] = fk("course.id")
    kind: Mapped[str] = mapped_column(String(16))
    target_code: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open")
    share_at_open: Mapped[float] = mapped_column(Float)
    students_at_open: Mapped[list[str]] = mapped_column(JSONB)
    aid: Mapped[str | None] = mapped_column(String(32))
    """Aide choisie par l'enseignant (reexpliquer, exemple, activite, groupes, remediation, verifier)."""
    note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL", index=False)
    share_at_decision: Mapped[float | None] = mapped_column(Float)
    postponed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
