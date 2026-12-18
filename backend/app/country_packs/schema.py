"""Format d'un pack pays (document de référence v1.3, 20.4 ; docs/17-packs-pays.md).

Un pack pays est un dossier versionné de fichiers YAML :

  pack.yaml        manifeste : code, version, pays, langues, types d'établissement
  structure.yaml   niveaux de la maternelle à l'université, rattachés à la CITE 2011 (pivot entre pays)
  subjects.yaml    catalogue des matières, et matières par niveau
  grading.yaml     barème (pourcentage, /20, lettres…) et seuils
  calendar.yaml    année scolaire ou universitaire et ses périodes
  legal.yaml       profil légal : consentement parental, conservation, hébergement, IA
  curriculum.yaml  programme : attendus par niveau, et compétences des packs chapitres qui les couvrent
  settings.yaml    (facultatif) valeurs de réglages imposées ou proposées par le pays
  exams.yaml       (facultatif) examens nationaux (Brevet, Bac, BEM…) et sources officielles de leurs sujets

Aucune règle de pays n'est écrite dans le code : elle vient d'ici.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CITE_LEVELS = range(0, 9)
"""CITE 2011 (ISCED) : 0 éducation de la petite enfance … 8 doctorat."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Manifest(Strict):
    code: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: str = Field(pattern=r"^\d+\.\d+(\.\d+)?$")
    name: str
    country: str | None = Field(None, pattern=r"^[A-Z]{2}$", description="ISO 3166-1 ; vide : pack générique")
    locales: list[str] = Field(min_length=1)
    institution_types: list[dict[str, str]] = Field(default_factory=list)
    """[{code, label}] : école primaire, collège, université, centre de formation…"""


class Level(Strict):
    code: str
    label: str
    cite: int = Field(ge=0, le=8)
    cycle: str | None = None
    order: int | None = None


class Structure(Strict):
    levels: list[Level] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self):
        codes = [lv.code for lv in self.levels]
        dups = {c for c in codes if codes.count(c) > 1}
        if dups:
            raise ValueError(f"niveaux en double : {sorted(dups)}")
        return self


class Subject(Strict):
    code: str
    label: str


class Subjects(Strict):
    catalog: list[Subject] = Field(min_length=1)
    by_level: dict[str, list[str]] = Field(default_factory=dict)
    """Matières par niveau (code de niveau → codes de matières) ; un niveau absent reçoit tout le catalogue."""


class Grading(Strict):
    scale: Literal["percent", "points", "letters", "competencies"]
    max: float | None = None
    pass_mark: float | None = None
    letters: list[dict[str, float | str]] = Field(default_factory=list)


class Period(Strict):
    code: str
    label: str


class Calendar(Strict):
    year_start_month: int | None = Field(None, ge=1, le=12)
    """Mois de rentrée ; vide : calendrier libre, fixé par l'établissement."""
    periods: list[Period] = Field(default_factory=list)


class Legal(Strict):
    reference: str
    parental_consent_under: int = Field(ge=0, le=21)
    retention_years: float = Field(gt=0)
    hosting: Literal["any", "region", "country"] = "any"
    foreign_ai_api: bool = True
    authority: str | None = None
    to_confirm: bool = True
    """Vrai tant qu'un juriste du pays ne l'a pas confirmé (aucun pilote avant)."""
    majority_age: int = Field(18, ge=10, le=25)
    """Âge de la majorité : un élève majeur peut, si `guardians_see_adult_grades` est faux, fermer l'accès de ses
    parents à ses notes (espace Vie de classe)."""
    guardians_see_adult_grades: bool = True
    retention: dict[Literal["grades", "messages", "attachments", "notifications"], float] = Field(default_factory=dict)
    """Durée de conservation par type de donnée, en années ; un type absent garde `retention_years`."""

    def retention_for(self, kind: str) -> float:
        return float(self.retention.get(kind, self.retention_years))  # type: ignore[call-overload]


class CompetencyRef(Strict):
    pack: str
    competency: str


class Expectation(Strict):
    """Attendu du programme (« résoudre une équation du premier degré »)."""

    code: str
    level: str
    subject: str
    label: str
    covered_by: list[CompetencyRef] = Field(default_factory=list)


class Curriculum(Strict):
    name: str
    expectations: list[Expectation] = Field(default_factory=list)


class ExamSubject(Strict):
    subject: str
    duration_min: int = Field(gt=0, le=600)
    points: float = Field(gt=0)
    """Total des points du sujet (ex. 100 pour les mathématiques du Brevet)."""


class Exam(Strict):
    """Examen national (Brevet, Bac, BEM…) : son niveau et ses épreuves."""

    code: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    label: str
    level: str
    subjects: list[ExamSubject] = Field(min_length=1)


class ExamSource(Strict):
    """Source officielle de sujets : seuls ses domaines peuvent être téléchargés, et sa licence suit chaque sujet."""

    code: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    label: str
    publisher: str
    url: str | None = None
    domains: list[str] = Field(default_factory=list)
    """Sites d'où un sujet peut être téléchargé ; vide : import par fichier seulement."""
    exams: list[str] = Field(min_length=1)
    licence: str
    reuse: Literal["allowed", "to_confirm", "forbidden"] = "to_confirm"
    """`allowed` : réutilisation commerciale permise ; `to_confirm` : à vérifier avant publication ;
    `forbidden` : la source ne peut pas alimenter la bibliothèque."""


class Exams(Strict):
    exams: list[Exam] = Field(default_factory=list)
    sources: list[ExamSource] = Field(default_factory=list)


class CountryPack(Strict):
    manifest: Manifest
    structure: Structure
    subjects: Subjects
    grading: Grading
    calendar: Calendar
    legal: Legal
    curriculum: Curriculum
    settings: dict[str, object] = Field(default_factory=dict)
    exams: Exams = Field(default_factory=Exams)

    @property
    def ref(self) -> str:
        return f"{self.manifest.code}@{self.manifest.version}"
