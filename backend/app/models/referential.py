"""Référentiel : contenu d'un pack de chapitre (docs/02 §3.2 et §3.3)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import VALIDATION_STATUSES, Base, PackContent, Timestamped, enum_check, fk, uuid_pk

EMBEDDING_DIM = 1024
"""Dimension des plongements des passages de documents. À ajuster au modèle d'embedding retenu."""


def _pk(table: str) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey(f"{table}.id", ondelete="CASCADE"), primary_key=True)


# --------------------------------------------------------------------------- pack et politique
class ChapterPack(Base, Timestamped):
    __tablename__ = "chapter_pack"
    __table_args__ = (enum_check("validation_status", VALIDATION_STATUSES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(100), unique=True)
    version: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(300))
    discipline: Mapped[str] = mapped_column(String(64))
    level: Mapped[dict[str, Any] | None]
    locale: Mapped[str] = mapped_column(String(16), default="fr-FR")
    domain_engine: Mapped[str] = mapped_column(String(100))
    domain_engine_config: Mapped[dict[str, Any] | None]
    validation_status: Mapped[str] = mapped_column(String(16), default="proposed")
    source_checksum: Mapped[str | None] = mapped_column(String(64))
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MasteryPolicy(Base, Timestamped):
    __tablename__ = "mastery_policy"
    __table_args__ = (UniqueConstraint("pack_id", "version", name="uq_mastery_policy_pack_version"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    pack_id: Mapped[uuid.UUID] = fk("chapter_pack.id")
    version: Mapped[int] = mapped_column(Integer)
    evidence_weights: Mapped[dict[str, Any]]
    window: Mapped[int] = mapped_column(Integer)
    rules: Mapped[dict[str, Any]]
    """Le reste de mastery_policy.yaml : états, confiance, cycle des diagnostics, politique du tuteur."""


class ContentRevision(Base, Timestamped):
    """Ancienne version d'un objet de contenu : « l'ancienne version est conservée » (docs/02 §2)."""

    __tablename__ = "content_revision"
    id: Mapped[uuid.UUID] = uuid_pk()
    object_type: Mapped[str] = mapped_column(String(64), index=True)
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]]


# --------------------------------------------------------------------------- ressources
class Resource(Base, Timestamped):
    """4. Document pédagogique importé."""

    __tablename__ = "resource"
    __table_args__ = (enum_check("processing_status", ("pending", "extracting", "extracted", "validated", "failed")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str | None] = mapped_column(String(64), unique=True)
    course_id: Mapped[uuid.UUID | None] = fk("course.id", nullable=True)
    pack_id: Mapped[uuid.UUID | None] = fk("chapter_pack.id", nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    mime_type: Mapped[str] = mapped_column(String(200))
    file_uri: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    uploaded_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[str] = mapped_column(String(16), default="pending")
    error_message: Mapped[str | None] = mapped_column(Text)
    lineage_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    """Toutes les versions d'un même document partagent cet identifiant (versionnement, F2.1)."""
    original_filename: Mapped[str | None] = mapped_column(String(300))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    student_visible: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    """Montré aux élèves dans le dossier « Cours » (espace Vie de classe). Le prof coche document par document."""



class ResourceCourse(Base):
    """Classes pour lesquelles un document sert (sources du tuteur, liste des documents, éléments à valider).
    Un document est déposé UNE fois et partagé : par défaut, avec toutes les classes de la progression."""

    __tablename__ = "resource_course"
    resource_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resource.id", ondelete="CASCADE"), primary_key=True)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id", ondelete="CASCADE"), primary_key=True,
                                                 index=True)

class ResourceChunk(Base):
    __tablename__ = "resource_chunk"
    __table_args__ = (enum_check("kind", ("heading", "paragraph", "list", "table", "exercise")),
                      Index("ix_resource_chunk_embedding_model", "resource_id", "embedding_model"))
    id: Mapped[uuid.UUID] = uuid_pk()
    resource_id: Mapped[uuid.UUID] = fk("resource.id")
    order: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))
    anchor: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    locator: Mapped[dict[str, Any] | None]
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    """Modèle qui a produit `embedding` (« ollama:bge-m3 », « lexical:v1 ») : on ne compare que des vecteurs
    du même modèle (app/ai/embeddings.py)."""


# --------------------------------------------------------------------------- notions
class Concept(Base, PackContent):
    """5. Notion."""

    __tablename__ = "concept"
    __table_args__ = PackContent.content_constraints("concept")
    label: Mapped[str] = mapped_column(String(300))
    definition: Mapped[str] = mapped_column(Text, default="")


class ConceptRelation(Base):
    __tablename__ = "concept_relation"
    __table_args__ = (enum_check("type", (
        "part_of", "depends_on", "specializes", "extends", "represents", "checks", "defined_for", "produces",
        "analogous_to")),)
    from_id: Mapped[uuid.UUID] = _pk("concept")
    to_id: Mapped[uuid.UUID] = _pk("concept")
    type: Mapped[str] = mapped_column(String(32), primary_key=True)


# --------------------------------------------------------------------------- compétences
class Competency(Base, PackContent):
    """6. Compétence."""

    __tablename__ = "competency"
    __table_args__ = PackContent.content_constraints("competency")
    label: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    student_label: Mapped[str | None] = mapped_column(Text)
    """Formulation pour l'élève (« Je sais… »)."""


class CompetencyCriterion(Base):
    __tablename__ = "competency_criterion"
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    order: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)


class CompetencyConcept(Base):
    __tablename__ = "competency_concept"
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    concept_id: Mapped[uuid.UUID] = _pk("concept")


class CompetencyRequirement(Base):
    """Graphe acyclique : `competency` requiert `required`."""

    __tablename__ = "competency_requirement"
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    required_id: Mapped[uuid.UUID] = _pk("competency")


class Prerequisite(Base, PackContent):
    """7. Prérequis d'un chapitre antérieur."""

    __tablename__ = "prerequisite"
    __table_args__ = PackContent.content_constraints("prerequisite")
    label: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    external_competency_id: Mapped[uuid.UUID | None] = fk("competency.id", nullable=True, ondelete="SET NULL")
    level: Mapped[str | None] = mapped_column(String(16))
    """Classe où la compétence est enseignée (« 5e », « 4e »…)."""
    capsule: Mapped[str | None] = mapped_column(String(120))
    """Capsule interactive qui reprend ce prérequis, si elle existe."""


class PrerequisiteIndicator(Base):
    __tablename__ = "prerequisite_indicator"
    id: Mapped[uuid.UUID] = uuid_pk()
    prerequisite_id: Mapped[uuid.UUID] = fk("prerequisite.id")
    order: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)


class CompetencyPrerequisite(Base):
    __tablename__ = "competency_prerequisite"
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    prerequisite_id: Mapped[uuid.UUID] = _pk("prerequisite")


# --------------------------------------------------------------------------- erreurs types
class Misconception(Base, PackContent):
    """16. Erreur type."""

    __tablename__ = "misconception"
    __table_args__ = PackContent.content_constraints("misconception")
    label: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    likely_cause: Mapped[str] = mapped_column(Text, default="")
    example_from: Mapped[str | None] = mapped_column(Text)
    example_to: Mapped[str | None] = mapped_column(Text)


class MisconceptionCompetency(Base):
    __tablename__ = "misconception_competency"
    misconception_id: Mapped[uuid.UUID] = _pk("misconception")
    competency_id: Mapped[uuid.UUID] = _pk("competency")


DETECTOR_TYPES = ("step_mutation", "answer_signature", "notation", "context", "figure")


class MisconceptionDetector(Base):
    __tablename__ = "misconception_detector"
    __table_args__ = (enum_check("type", DETECTOR_TYPES),)
    id: Mapped[uuid.UUID] = uuid_pk()
    misconception_id: Mapped[uuid.UUID] = fk("misconception.id")
    order: Mapped[int] = mapped_column(Integer, default=0)
    type: Mapped[str] = mapped_column(String(32))
    rule: Mapped[str] = mapped_column(String(100))
    """Nom de la mutation (step_mutation, answer_signature) ou de la règle (notation, context)."""
    params: Mapped[dict[str, Any] | None]


class MisconceptionIntervention(Base):
    __tablename__ = "misconception_intervention"
    misconception_id: Mapped[uuid.UUID] = _pk("misconception")
    intervention_id: Mapped[uuid.UUID] = _pk("intervention")
    order: Mapped[int] = mapped_column(Integer, default=0)


class MisconceptionPrerequisite(Base):
    __tablename__ = "misconception_prerequisite"
    misconception_id: Mapped[uuid.UUID] = _pk("misconception")
    prerequisite_id: Mapped[uuid.UUID] = _pk("prerequisite")


# --------------------------------------------------------------------------- interventions
class Intervention(Base, PackContent):
    """13. Action pédagogique du catalogue."""

    __tablename__ = "intervention"
    __table_args__ = (
        *PackContent.content_constraints("intervention"),
        enum_check("kind", ("explanation", "visual_representation", "guided_exercise", "contrasting_examples",
                            "reminder")),
        enum_check("success_rule", ("all_correct", "all_correct_with_steps")),
    )
    label: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(32))
    explanation: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[int] = mapped_column(Integer, default=1)
    duration_min: Mapped[int | None] = mapped_column(Integer)
    success_rule: Mapped[str] = mapped_column(String(32), default="all_correct")


class InterventionTarget(Base):
    __tablename__ = "intervention_target"
    intervention_id: Mapped[uuid.UUID] = _pk("intervention")
    misconception_id: Mapped[uuid.UUID] = _pk("misconception")


class InterventionActivity(Base):
    __tablename__ = "intervention_activity"
    __table_args__ = (enum_check("phase", ("remediation", "verification")),)
    intervention_id: Mapped[uuid.UUID] = _pk("intervention")
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    phase: Mapped[str] = mapped_column(String(16), primary_key=True)
    order: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- activités
ACTIVITY_TYPES = ("equation", "inequation", "identification", "verification", "true_false", "problem", "number_line",
                  "construction")
ACTIVITY_ROLES = ("practice", "discriminating", "remediation", "verification", "assessment")


class Activity(Base, PackContent):
    """8. Exercice ou activité (y compris une question d'évaluation, rôle `assessment`).

    Les champs math_* et expected_* sont ceux du moteur algébrique (docs/02 §3.3) ; un autre moteur
    utilisera ActivityDomainPayload. Le cœur ne les lit jamais.
    """

    __tablename__ = "activity"
    __table_args__ = (
        *PackContent.content_constraints("activity"),
        enum_check("type", ACTIVITY_TYPES),
        enum_check("role", ACTIVITY_ROLES),
        enum_check("input_mode", ("steps", "final", "form", "figure")),
    )
    title: Mapped[str] = mapped_column(String(300), default="")
    type: Mapped[str] = mapped_column(String(32))
    statement: Mapped[str] = mapped_column(Text)
    math_relation: Mapped[str | None] = mapped_column(Text)
    math_candidate: Mapped[str | None] = mapped_column(Text)
    math_claim: Mapped[str | None] = mapped_column(Text)
    expected_solution: Mapped[str | None] = mapped_column(Text)
    expected_number_line_bound: Mapped[str | None] = mapped_column(String(64))
    expected_number_line_closed: Mapped[bool | None] = mapped_column(Boolean)
    expected_number_line_side: Mapped[str | None] = mapped_column(String(8))
    expected_boolean: Mapped[bool | None] = mapped_column(Boolean)
    expected_justification: Mapped[str | None] = mapped_column(Text)
    context_answer: Mapped[int | None] = mapped_column(Integer)
    context_rule: Mapped[str | None] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(16))
    difficulty: Mapped[int | None] = mapped_column(Integer)
    input_mode: Mapped[str] = mapped_column(String(8), default="steps")
    prerequisite_id: Mapped[uuid.UUID | None] = fk("prerequisite.id", nullable=True, ondelete="SET NULL")
    """Exercice de rappel sur un prérequis d'une classe antérieure (sans compétence du chapitre)."""
    engine_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActivityCompetency(Base):
    __tablename__ = "activity_competency"
    __table_args__ = (enum_check("role", ("main", "secondary")),)
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    role: Mapped[str] = mapped_column(String(16), default="main")
    order: Mapped[int] = mapped_column(Integer, default=0)


class ActivityDiscriminates(Base):
    __tablename__ = "activity_discriminates"
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    misconception_id: Mapped[uuid.UUID] = _pk("misconception")
    order: Mapped[int] = mapped_column(Integer, default=0)


class WorkedSolutionStep(Base):
    __tablename__ = "worked_solution_step"
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    order: Mapped[int] = mapped_column(Integer, primary_key=True)
    line: Mapped[str] = mapped_column(Text)


class ExpectedField(Base):
    __tablename__ = "expected_field"
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    order: Mapped[int] = mapped_column(Integer, default=0)


class ActivityDomainPayload(Base):
    """Extension pour les moteurs de domaine autres que l'algèbre (géométrie, physique...)."""

    __tablename__ = "activity_domain_payload"
    activity_id: Mapped[uuid.UUID] = _pk("activity")
    engine: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[dict[str, Any]]


# --------------------------------------------------------------------------- fiches méthodes (résumé de cours)
class Method(Base, PackContent):
    """Section du résumé de cours côté élève : l'essentiel du chapitre ou une fiche méthode.

    Les exemples sont vérifiés par le moteur de domaine au chargement du pack, puis à nouveau avant
    chaque affichage : un exemple qui ne passe pas la vérification n'est jamais montré à l'élève.
    """

    __tablename__ = "method"
    __table_args__ = (*PackContent.content_constraints("method"), enum_check("kind", ("essential", "method")))
    kind: Mapped[str] = mapped_column(String(16), default="method")
    """essential : points à retenir du chapitre ; method : fiche méthode."""
    label: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    order: Mapped[int] = mapped_column(Integer, default=0)
    steps: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    tips: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    """[{text, misconceptions: [codes]}]"""
    examples: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    """Exemples résolus, au format WorkedExample du schéma de pack."""


class MethodCompetency(Base):
    __tablename__ = "method_competency"
    method_id: Mapped[uuid.UUID] = _pk("method")
    competency_id: Mapped[uuid.UUID] = _pk("competency")
    order: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- indices du tuteur
class HintLadder(Base, PackContent):
    """Échelle d'indices progressifs pour une erreur type OU une compétence (hints.yaml du pack).

    Niveaux 1 (relance) et 3 (règle) : textes rédigés et validables ; niveau 2 : calculé par le moteur ;
    niveau 4 : exemple semblable résolu, revérifié par le moteur avant chaque affichage.
    """

    __tablename__ = "hint_ladder"
    __table_args__ = PackContent.content_constraints("hint_ladder")
    misconception_id: Mapped[uuid.UUID | None] = fk("misconception.id", nullable=True)
    competency_id: Mapped[uuid.UUID | None] = fk("competency.id", nullable=True)
    nudge: Mapped[str] = mapped_column(Text)
    nudge_error: Mapped[str | None] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)
    method_code: Mapped[str | None] = mapped_column(String(64))
    """Fiche méthode du résumé de cours à relire (code de `method`)."""
    example: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """Exemple semblable, au format WorkedExample du schéma de pack."""


# --------------------------------------------------------------------------- évaluations
class Assessment(Base, PackContent):
    """9. Évaluation."""

    __tablename__ = "assessment"
    __table_args__ = PackContent.content_constraints("assessment")
    course_id: Mapped[uuid.UUID | None] = fk("course.id", nullable=True, ondelete="SET NULL")
    title: Mapped[str] = mapped_column(String(300))
    duration_min: Mapped[int | None] = mapped_column(Integer)
    total_points: Mapped[float | None] = mapped_column(Float)
    source_resource_id: Mapped[uuid.UUID | None] = fk("resource.id", nullable=True, ondelete="SET NULL")


class AssessmentItem(Base):
    __tablename__ = "assessment_item"
    id: Mapped[uuid.UUID] = uuid_pk()
    assessment_id: Mapped[uuid.UUID] = fk("assessment.id")
    order: Mapped[int] = mapped_column(Integer)
    points: Mapped[float | None] = mapped_column(Float)
    activity_id: Mapped[uuid.UUID] = fk("activity.id")


class RubricCriterion(Base):
    __tablename__ = "rubric_criterion"
    id: Mapped[uuid.UUID] = uuid_pk()
    item_id: Mapped[uuid.UUID] = fk("assessment_item.id")
    order: Mapped[int] = mapped_column(Integer, default=0)
    points: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)


# --------------------------------------------------------------------------- extraction (module 2)
EXTRACTION_KINDS = ("concept", "definition", "competency", "objective", "prerequisite", "misconception", "method",
                    "example", "exercise")


class ExtractionRun(Base, Timestamped):
    """Une exécution de l'extraction pédagogique sur une version de ressource (F2.3)."""

    __tablename__ = "extraction_run"
    __table_args__ = (enum_check("status", ("running", "succeeded", "failed")),)
    id: Mapped[uuid.UUID] = uuid_pk()
    resource_id: Mapped[uuid.UUID] = fk("resource.id")
    llm_call_id: Mapped[uuid.UUID | None] = fk("llm_call.id", nullable=True, ondelete="SET NULL")
    prompt_id: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="running")
    error: Mapped[str | None] = mapped_column(Text)
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    steps_done: Mapped[int] = mapped_column(Integer, default=0)
    steps_total: Mapped[int] = mapped_column(Integer, default=1)
    """Progression : nombre d'appels au modèle faits / prévus (plusieurs en extraction découpée)."""
    requested_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExtractedItem(Base, Timestamped):
    """Élément proposé par l'IA, en attente de décision de l'enseignant.

    Zone de PROPOSITION, distincte du référentiel : rien ici n'est lu par le tuteur ni par l'analyse
    des réponses (RG-T03). Un élément validé est fusionné dans le référentiel (objet existant ou
    nouvel objet), avec sa provenance ; l'élément lui-même est conservé pour l'audit.
    """

    __tablename__ = "extracted_item"
    __table_args__ = (
        enum_check("kind", EXTRACTION_KINDS),
        enum_check("status", VALIDATION_STATUSES),
        enum_check("match_method", ("ai", "lexical", "teacher")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    run_id: Mapped[uuid.UUID] = fk("extraction_run.id")
    resource_id: Mapped[uuid.UUID] = fk("resource.id")
    order: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text, default="")
    rationale: Mapped[str] = mapped_column(Text, default="")
    # source (F2.4) : bloc + citation vérifiée par le code, avec décalages dans le texte du bloc
    source_chunk_id: Mapped[uuid.UUID | None] = fk("resource_chunk.id", nullable=True, ondelete="SET NULL")
    source_anchor: Mapped[str | None] = mapped_column(String(200))
    source_quote: Mapped[str | None] = mapped_column(Text)
    source_start: Mapped[int | None] = mapped_column(Integer)
    source_end: Mapped[int | None] = mapped_column(Integer)
    sourced: Mapped[bool] = mapped_column(Boolean, default=False)
    # rapprochement avec le référentiel (F2.5)
    match_code: Mapped[str | None] = mapped_column(String(64))
    match_method: Mapped[str | None] = mapped_column(String(16))
    match_score: Mapped[float | None] = mapped_column(Float)
    # décision
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    original: Mapped[dict[str, Any] | None]
    """Proposition brute de l'IA, conservée quand l'enseignant modifie l'élément."""
    merged_object_type: Mapped[str | None] = mapped_column(String(64))
    merged_object_id: Mapped[uuid.UUID | None]
    merged_code: Mapped[str | None] = mapped_column(String(64))
    decided_by: Mapped[uuid.UUID | None] = fk("app_user.id", nullable=True, ondelete="SET NULL")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReferentialSource(Base, Timestamped):
    """Lien entre un objet du référentiel et un passage de ressource qui le traite (module 3 : « chaque
    compétence est reliée aux ressources »). Créé quand l'enseignant valide un élément extrait."""

    __tablename__ = "referential_source"
    __table_args__ = (UniqueConstraint("object_type", "object_id", "chunk_id", name="uq_referential_source_link"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    object_type: Mapped[str] = mapped_column(String(64))
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    resource_id: Mapped[uuid.UUID] = fk("resource.id")
    chunk_id: Mapped[uuid.UUID | None] = fk("resource_chunk.id", nullable=True, ondelete="SET NULL")
    extracted_item_id: Mapped[uuid.UUID | None] = fk("extracted_item.id", nullable=True, ondelete="SET NULL")
    quote: Mapped[str | None] = mapped_column(Text)
