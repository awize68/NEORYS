"""État de maîtrise d'une compétence, recalculé à partir des preuves (décision D8).

Quatre états évalués dans l'ordre de mastery_policy.yaml : non observée, fragile, maîtrisée,
en cours. L'explication renvoyée sert au bouton « Pourquoi ? » de l'interface.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.evidence import EvidenceItem
from app.i18n.messages import tr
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
        return MasteryResult("not_observed", 0, 0, tr("mastery.none"))
    win = evs[-policy.window:]
    pos = sum(e.weight for e in win if e.polarity > 0)
    n = len(evs)
    if evs[-1].polarity < 0:
        return MasteryResult("fragile", pos, n, tr("mastery.lastNegative"))
    if active_diag:
        return MasteryResult("fragile", pos, n, tr("mastery.openHypothesis"))
    strong = any(e.polarity > 0 and e.strong for e in win)
    recent_neg = any(e.polarity < 0 for e in evs[-3:])
    if pos >= MASTERED_THRESHOLD and strong and not recent_neg and not resolving_diag:
        return MasteryResult(
            "mastered", pos, n,
            tr("mastery.mastered", pos=f"{pos:g}", t=MASTERED_THRESHOLD, n=len(win)))
    reasons = []
    if pos < MASTERED_THRESHOLD:
        reasons.append(tr("mastery.lowWeight", pos=f"{pos:g}", t=MASTERED_THRESHOLD))
    if not strong:
        reasons.append(tr("mastery.noStrong")
                       + (tr("mastery.withoutHint") if any(e.polarity > 0 and e.hint_level for e in win) else ""))
    if recent_neg:
        reasons.append(tr("mastery.recentError"))
    if resolving_diag:
        reasons.append(tr("mastery.resolving"))
    return MasteryResult("in_progress", pos, n, tr("mastery.inProgress", r=" ; ".join(reasons)))
