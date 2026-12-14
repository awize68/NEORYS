"""Transformation d'une analyse de réponse en preuves (Evidence) par compétence.

Règles (mastery_policy.yaml, décision D8) :
  - une erreur type reconnue produit une preuve négative sur les compétences de l'erreur type ;
  - une réponse juste produit une preuve positive dont le poids dépend de sa nature :
    réponse finale seule (1) < étapes observées (2) < activité discriminante ou de vérification (3) ;
  - une compétence secondaire de l'activité reçoit le poids multiplié par `secondary_role_factor` ;
  - une réussite obtenue avec des indices du tuteur pèse moins : ses preuves positives sont multipliées
    par `hints.positive_factor[niveau]` (niveau de l'indice le plus précis reçu pendant l'essai), et elle
    n'est plus une preuve forte à partir de `hints.not_strong_from_level`.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain_engines.base import Analysis
from app.packs.schema import Activity, MasteryPolicy, Misconception

STRONG_KINDS = {"discriminating_correct", "verification_correct"}


@dataclass
class EvidenceItem:
    competency: str
    polarity: int
    weight: float
    kind: str
    event: str
    session: str | None = None
    misconception: str | None = None
    hint_level: int = 0
    """Indice le plus précis reçu pendant l'essai (0 = sans aide)."""
    strong: bool = False
    """Preuve forte : réussite discriminante ou de vérification, sans aide décisive."""


def evidences_for(
    event_id: str,
    session: str | None,
    activity: Activity,
    res: Analysis,
    misconceptions: dict[str, Misconception],
    policy: MasteryPolicy,
    hint_level: int = 0,
) -> list[EvidenceItem]:
    w = policy.evidence_weights
    factor = policy.hint_factor(hint_level)
    assisted = policy.assisted(hint_level)
    sec = policy.secondary_role_factor
    role = activity.role
    out: list[EvidenceItem] = []
    mis = res.misconception
    mis_comps = set(misconceptions[mis].competencies) if mis else set()
    if mis:
        for c in misconceptions[mis].competencies:
            out.append(EvidenceItem(c, -1, w["misconception_detected"], "misconception_detected",
                                    event_id, session, mis, hint_level))
    if res.core_correct:
        if role in ("discriminating", "verification") or (role == "assessment" and activity.discriminates):
            kind = "verification_correct" if role == "verification" else "discriminating_correct"
        elif activity.type == "identification" or res.with_steps:
            kind = "steps_correct"
        else:
            kind = "final_answer_only_correct"
        for link in activity.competencies:
            if link.id in mis_comps or factor == 0:  # solution affichée : pas de réussite comptée
                continue
            f = 1 if link.role == "main" else sec
            out.append(EvidenceItem(link.id, 1, round(w[kind] * f * factor, 3), kind, event_id, session,
                                    hint_level=hint_level, strong=kind in STRONG_KINDS and not assisted))
    elif not mis:
        kind = "unclassified_error" if res.with_steps else "final_answer_only_wrong"
        for link in activity.competencies:
            if link.role == "main":
                out.append(EvidenceItem(link.id, -1, w[kind], kind, event_id, session, hint_level=hint_level))
    return out
