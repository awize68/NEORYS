"""Transformation d'une analyse de réponse en preuves (Evidence) par compétence.

Règles (mastery_policy.yaml, décision D8) :
  - une erreur type reconnue produit une preuve négative sur les compétences de l'erreur type ;
  - une réponse juste produit une preuve positive dont le poids dépend de sa nature :
    réponse finale seule (1) < étapes observées (2) < activité discriminante ou de vérification (3) ;
  - une compétence secondaire de l'activité reçoit le poids multiplié par `secondary_role_factor`.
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


def evidences_for(
    event_id: str,
    session: str | None,
    activity: Activity,
    res: Analysis,
    misconceptions: dict[str, Misconception],
    policy: MasteryPolicy,
) -> list[EvidenceItem]:
    w = policy.evidence_weights
    sec = policy.secondary_role_factor
    role = activity.role
    out: list[EvidenceItem] = []
    mis = res.misconception
    mis_comps = set(misconceptions[mis].competencies) if mis else set()
    if mis:
        for c in misconceptions[mis].competencies:
            out.append(EvidenceItem(c, -1, w["misconception_detected"], "misconception_detected",
                                    event_id, session, mis))
    if res.core_correct:
        if role in ("discriminating", "verification") or (role == "assessment" and activity.discriminates):
            kind = "verification_correct" if role == "verification" else "discriminating_correct"
        elif activity.type == "identification" or res.with_steps:
            kind = "steps_correct"
        else:
            kind = "final_answer_only_correct"
        for link in activity.competencies:
            if link.id in mis_comps:
                continue
            f = 1 if link.role == "main" else sec
            out.append(EvidenceItem(link.id, 1, w[kind] * f, kind, event_id, session))
    elif not mis:
        kind = "unclassified_error" if res.with_steps else "final_answer_only_wrong"
        for link in activity.competencies:
            if link.role == "main":
                out.append(EvidenceItem(link.id, -1, w[kind], kind, event_id, session))
    return out
