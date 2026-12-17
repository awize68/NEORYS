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

from app.figures.schema import FigureSpec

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
    level: str | None = None
    """Classe où la compétence est enseignée (« 5e », « 4e »…) : le recommandeur remonte vers elle."""
    capsule: str | None = None
    """Capsule interactive qui reprend ce prérequis (data/capsules/<id>.json), si elle existe."""


class Competency(_Base):
    id: str
    label: str
    student_label: str | None = None
    """Formulation pour l'élève (« Je sais… »), affichée dans son espace à la place du libellé enseignant."""
    description: str = ""
    observable_criteria: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)


class Detector(_Base):
    type: Literal["step_mutation", "answer_signature", "notation", "context", "figure"]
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
    figure: FigureSpec | None = None
    """Fenêtre « Figure » prévue par l'enseignant (docs/19-figures.md). Avec `type: construction`, la réponse de
    l'élève est la figure elle-même."""
    prerequisite: str | None = None
    """Exercice de rappel sur un prérequis d'une classe antérieure (prerequisites.yaml). Il ne porte aucune
    compétence du chapitre : il ne change ni la maîtrise, ni les diagnostics, ni la fiche élève."""
    # Questions d'évaluation uniquement
    points: float | None = None
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    assessment_id: str | None = None


class WorkedExample(_Base):
    """Exemple résolu d'une fiche méthode. Vérifié par le moteur de domaine comme une activité."""

    title: str = ""
    type: str
    statement: str
    math: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(default_factory=dict)
    worked_solution: list[str] = Field(default_factory=list)
    comments: list[str] = Field(default_factory=list)
    """Explication de chaque ligne du corrigé (même ordre ; la 1re ligne est l'énoncé)."""
    conclusion: str | None = None
    """Phrase de conclusion (problèmes) ; le nombre qu'elle annonce est la réponse de contexte vérifiée."""
    figure: FigureSpec | None = None
    """Construction semblable, montrée pas à pas (au lieu d'un corrigé ligne à ligne)."""

    def as_activity(self, code: str, competencies: list[str]) -> Activity:
        return Activity(id=code, title=self.title, type=self.type, statement=self.statement, math=self.math,
                        expected=self.expected, worked_solution=self.worked_solution, figure=self.figure,
                        competencies=[CompetencyLink(id=c) for c in competencies], role="practice")


class MethodTip(_Base):
    text: str
    misconceptions: list[str] = Field(default_factory=list)
    """Erreurs types que l'astuce aide à éviter : l'astuce est mise en avant si l'élève les rencontre."""


class Method(_Base):
    """Section du résumé de cours côté élève : « l'essentiel » (points à retenir) ou une fiche méthode
    (étapes, astuces et exemples résolus, vérifiés par le moteur de domaine)."""

    id: str
    kind: Literal["essential", "method"] = "method"
    label: str
    competencies: list[str] = Field(default_factory=list)
    summary: str = ""
    steps: list[str] = Field(default_factory=list)
    tips: list[MethodTip] = Field(default_factory=list)
    examples: list[WorkedExample] = Field(default_factory=list)
    source_ref: str | None = None

    def example_code(self, k: int) -> str:
        return f"{self.id}-EX{k + 1}"


class HintLadder(_Base):
    """Échelle d'indices progressifs du tuteur, pour une erreur type ou pour une compétence.

    Niveaux : 1 relance (`nudge`, ou `nudge_error` après une erreur non reconnue), 2 où et pourquoi
    (calculé par le moteur de domaine), 3 la règle (`rule`, avec la fiche méthode `method`),
    4 un exemple semblable résolu (`example`, vérifié par le moteur, jamais l'énoncé d'une activité).
    """

    id: str
    misconception: str | None = None
    competency: str | None = None
    nudge: str
    nudge_error: str | None = None
    rule: str
    method: str | None = None
    example: WorkedExample | None = None
    validation_status: ValidationStatus = "proposed"

    def example_code(self) -> str:
        return f"{self.id}-EX"


class Assessment(_Base):
    id: str
    title: str
    duration_min: int | None = None
    total_points: float | None = None
    items: list[Activity]


class SolutionAccess(_Base):
    """Quand l'élève peut afficher la solution rédigée (porte de sortie contre le découragement)."""

    after_all_hints: bool = True
    after_errors_on_same_line: int | None = 3
    after_minutes_without_progress: float | None = 6


class HintPolicy(_Base):
    positive_factor: dict[int, float] = Field(default_factory=lambda: {0: 1.0})
    not_strong_from_level: int = 99
    solution: SolutionAccess = Field(default_factory=SolutionAccess)


class MasteryPolicy(_Base):
    version: int
    evidence_weights: dict[str, float]
    secondary_role_factor: float = 0.5
    window: int = 6
    states: list[dict[str, Any]] = Field(default_factory=list)
    diagnostic_confidence: dict[str, Any] = Field(default_factory=dict)
    diagnostic_status: dict[str, Any] = Field(default_factory=dict)
    tutor_policy: list[dict[str, Any]] = Field(default_factory=list)
    hints: HintPolicy = Field(default_factory=lambda: HintPolicy())

    def hint_factor(self, level: int) -> float:
        """Facteur appliqué aux preuves positives d'une réussite obtenue avec un indice de ce niveau."""
        if level <= 0:
            return 1.0
        f = self.hints.positive_factor
        return float(f.get(level, f[max(f)] if f else 1.0))

    def assisted(self, level: int) -> bool:
        """La réussite a-t-elle été obtenue avec un indice trop précis pour être une preuve forte ?"""
        return level >= self.hints.not_strong_from_level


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
    methods: dict[str, Method] = Field(default_factory=dict)
    hints: dict[str, HintLadder] = Field(default_factory=dict)
    course_markdown: str | None = None

    @property
    def items(self) -> dict[str, Activity]:
        """Questions d'évaluation, indexées par code (A1-Q1…)."""
        return {it.id: it for a in self.assessments.values() for it in a.items}

    def misconceptions_for(self, act: Activity) -> dict[str, Misconception]:
        """Erreurs types à rechercher dans une réponse. Aucune pour un rappel de prérequis : une lacune de
        5e ou de 4e n'ouvre pas de diagnostic du chapitre (la fiche élève et le tableau de bord n'en dépendent pas)."""
        return {} if act.prerequisite else self.misconceptions

    def activity_or_item(self, code: str) -> Activity:
        if code in self.activities:
            return self.activities[code]
        return self.items[code]
