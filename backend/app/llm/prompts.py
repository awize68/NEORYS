"""Registre des prompts versionnés et de leurs schémas de sortie.

Modifier le texte d'un prompt = incrémenter sa version : `llm_call` garde la trace de la version
utilisée pour chaque objet proposé par l'IA.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field


class StudentExplanation(BaseModel):
    """Reformulation, pour l'élève, de l'explication validée d'une intervention."""

    text: str = Field(min_length=1, max_length=1500)
    reading_level: str = "college"
    source_intervention: str


class ExtractedItem(BaseModel):
    kind: str  # concept | competency | method | example | objective | prerequisite
    code_suggestion: str | None = None
    label: str
    source_anchor: str
    """Passage du document d'où vient l'élément (provenance `document`)."""
    rationale: str = ""


class DocumentExtraction(BaseModel):
    items: list[ExtractedItem]


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    template: str
    output_model: type[BaseModel]
    offline: Callable[[dict[str, Any]], dict[str, Any]] | None = None

    def render(self, variables: dict[str, Any]) -> str:
        return self.template.format(**variables)


def _offline_explanation(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : on renvoie le texte de référence VALIDÉ du catalogue, sans reformulation.
    return {"text": v["reference_explanation"].strip(), "reading_level": "college",
            "source_intervention": v["intervention_code"]}


def _offline_extraction(v: dict[str, Any]) -> dict[str, Any]:
    # Hors ligne : extraction pré-enregistrée (fournie par l'appelant, typiquement le pack de référence).
    return {"items": v.get("replay_items", [])}


PROMPTS: dict[str, Prompt] = {p.id: p for p in [
    Prompt(
        id="explain_intervention_for_student",
        version=1,
        template=(
            "Tu aides un élève de 3e. Reformule l'explication ci-dessous avec des phrases courtes, "
            "sans changer la méthode ni ajouter de nouvelle règle.\n"
            "Erreur observée : {misconception_label}\n"
            "Explication validée par l'enseignant :\n{reference_explanation}\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=StudentExplanation,
        offline=_offline_explanation,
    ),
    Prompt(
        id="extract_course_structure",
        version=1,
        template=(
            "Voici un cours découpé en blocs numérotés. Identifie les notions, définitions, méthodes, "
            "exemples, objectifs et prérequis. Pour chaque élément, indique le bloc source.\n{chunks}\n"
            "Réponds en JSON conforme au schéma fourni."
        ),
        output_model=DocumentExtraction,
        offline=_offline_extraction,
    ),
]}
