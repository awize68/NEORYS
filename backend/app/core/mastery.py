"""État de maîtrise d'une compétence, recalculé à partir des preuves (décision D8).

Quatre états évalués dans l'ordre de mastery_policy.yaml : non observée, fragile, maîtrisée,
en cours. L'explication renvoyée sert au bouton « Pourquoi ? » de l'interface.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.evidence import EvidenceItem
from app.packs.schema import MasteryPolicy

MASTERED_THRESHOLD = 6


@dataclass
class MasteryResult:
    state: str
    positive_weight: float
    evidence_count: int
    explanation: str


def mastery_state(
    evs: list[EvidenceItem], policy: MasteryPolicy, active_diag: bool, resolving_diag: bool
) -> MasteryResult:
    if not evs:
        return MasteryResult("not_observed", 0, 0, "Aucune preuve pour cette compétence.")
    win = evs[-policy.window:]
    pos = sum(e.weight for e in win if e.polarity > 0)
    n = len(evs)
    if evs[-1].polarity < 0:
        return MasteryResult("fragile", pos, n, "La preuve la plus récente est négative.")
    if active_diag:
        return MasteryResult("fragile", pos, n, "Une hypothèse de difficulté ouverte vise cette compétence.")
    strong = any(e.polarity > 0 and e.strong for e in win)
    recent_neg = any(e.polarity < 0 for e in evs[-3:])
    if pos >= MASTERED_THRESHOLD and strong and not recent_neg and not resolving_diag:
        return MasteryResult(
            "mastered", pos, n,
            f"Poids positif {pos:g} ≥ {MASTERED_THRESHOLD} sur les {len(win)} dernières preuves, "
            "dont au moins une preuve discriminante ou de vérification, et aucune erreur récente.")
    reasons = []
    if pos < MASTERED_THRESHOLD:
        reasons.append(f"poids positif {pos:g} < {MASTERED_THRESHOLD}")
    if not strong:
        reasons.append("aucune réussite à une activité discriminante ou de vérification"
                       + (" obtenue sans indice décisif" if any(e.polarity > 0 and e.hint_level for e in win) else ""))
    if recent_neg:
        reasons.append("une erreur parmi les 3 dernières preuves")
    if resolving_diag:
        reasons.append("remédiation en cours : pas de maîtrise déclarée le jour même")
    return MasteryResult("in_progress", pos, n, "En cours : " + " ; ".join(reasons) + ".")
