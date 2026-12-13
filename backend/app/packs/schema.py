"""Schéma d'un pack de chapitre.

Ces modèles Pydantic jouent deux rôles :
  1. valider les fichiers YAML d'un pack avant tout chargement en base ;
  2. servir de représentation « domaine » du pack, indépendante de la base,
     consommée par le cœur pédagogique (core/) et les moteurs de domaine.

Le cœur ne connaît aucun chapitre : il ne manipule que ces objets génériques.
Les champs `math` et `expected` d'une activité sont propres au moteur de domaine
déclaré par le pack ; le cœur ne les lit jamais.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ValidationStatus = Literal["proposed", "validated", "to_review", "rejected"]


class _Base(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=False)


class Provenance(_Base):
    type: str = "teacher_authored"
    source_ref: str | None = None


class DomainEngineRef(_Base):
    id: str
    implementation: str | None = None
    variable: str | None = None
    domain: str | None = None


class PackManifest(_Base):
    id: str
    version: str
    title: str
    discipline: str
    level: dict[str, Any] = Field(default_factory=dict)
    locale: str = "fr-FR"
    domain_engine: DomainEngineRef
    files: dict[str, str]
    provenance: dict[str, Any] = Field(default_factory=dict)
    validation_status: ValidationStatus = "proposed"


class Concept(_Base):
    id: str
    label: str
    definition: str = ""
    source_ref: str | None = None


class ConceptRelation(_Base):
    from_: str = Field(alias="from")
    to: str
    type: str


class Prerequisite(_Base):
    id: str
    label: str
    description: str = ""
    indicators: list[str] = Field(default_factory=list)
    external_competency_ref: str | None = None


class Competency(_Base):
    id: str
    label: str
    description: str = ""
    observable_criteria: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)


class Detector(_Base):
    type: Literal["step_mutation", "answer_signature", "notation", "context"]
    mutation: str | None = None
    rule: str | None = None


class Misconception(_Base):
    id: str
    label: str
    description: str = ""
    example: dict[str, str] = Field(default_factory=dict)
    competencies: list[str]
    detectors: list[Detector] = Field(default_factory=list)
    likely_cause: str = ""
    interventions: list[str] = Field(default_factory=list)
    related_prerequisites: list[str] = Field(default_factory=list)


class Intervention(_Base):
    id: str
    label: str
    kind: str
    targets: list[str]
    priority: int = 1
    duration_min: int | None = None
    explanation: str = ""
    activities: list[str] = Field(default_factory=list)
    verification: list[str] = Field(default_factory=list)
    success_rule: str = "all_correct"


class CompetencyLink(_Base):
    id: str
    role: Literal["main", "secondary"] = "main"


class Activity(_Base):
    """Activité du pack, ou question d'évaluation (rôle `assessment`)."""

    id: str
    title: str = ""
    type: str
    statement: str
    math: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(default_factory=dict)
    worked_solution: list[str] = Field(default_factory=list)
    competencies: list[CompetencyLink]
    difficulty: int | None = None
    role: str = "practice"
    discriminates: list[str] = Field(default_factory=list)
    input_mode: str = "steps"
    # Questions d'évaluation uniquement
    points: float | None = None
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    assessment_id: str | None = None


class Assessment(_Base):
    id: str
    title: str
    duration_min: int | None = None
    total_points: float | None = None
    items: list[Activity]


class MasteryPolicy(_Base):
    version: int
    evidence_weights: dict[str, float]
    secondary_role_factor: float = 0.5
    window: int = 6
    states: list[dict[str, Any]] = Field(default_factory=list)
    diagnostic_confidence: dict[str, Any] = Field(default_factory=dict)
    diagnostic_status: dict[str, Any] = Field(default_factory=dict)
    tutor_policy: list[dict[str, Any]] = Field(default_factory=list)


class Pack(BaseModel):
    """Représentation complète d'un pack, indexée par code."""

    manifest: PackManifest
    concepts: dict[str, Concept]
    concept_relations: list[ConceptRelation]
    prerequisites: dict[str, Prerequisite]
    competencies: dict[str, Competency]
    misconceptions: dict[str, Misconception]
    interventions: dict[str, Intervention]
    activities: dict[str, Activity]
    assessments: dict[str, Assessment]
    policy: MasteryPolicy
    course_markdown: str | None = None

    @property
    def items(self) -> dict[str, Activity]:
        """Questions d'évaluation, indexées par code (A1-Q1…)."""
        return {it.id: it for a in self.assessments.values() for it in a.items}

    def activity_or_item(self, code: str) -> Activity:
        if code in self.activities:
            return self.activities[code]
        return self.items[code]
