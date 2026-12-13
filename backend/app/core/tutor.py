"""Politique du tuteur : sélection DÉTERMINISTE de l'action suivante (tutor_policy du pack).

Le tuteur ne choisit que dans le catalogue du pack (interventions et activités validées).
Le LLM pourra rédiger l'explication, jamais choisir l'action.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.packs.schema import Pack

CONF_ORDER = {"high": 0, "medium": 1, "low": 2}
# Les activités de vérification d'une intervention ne servent de pré-test qu'en dernier recours.
ROLE_ORDER = {"discriminating": 0, "practice": 1, "verification": 2, "remediation": 3}


@dataclass
class Decision:
    misconception: str
    action: str  # discriminating_activity | intervention | escalate_to_teacher | ask_teacher
    intervention: str | None = None
    activity: str | None = None
    rule: str = ""
    rationale: str = ""

    def as_expected(self) -> dict:
        """Forme utilisée dans data/demo/expected_states.yaml."""
        d = {"misconception": self.misconception, "action": self.action}
        if self.intervention:
            d["intervention"] = self.intervention
        if self.activity:
            d["activity"] = self.activity
        return d


def topo_rank(pack: Pack) -> dict[str, int]:
    rank: dict[str, int] = {}

    def depth(c: str) -> int:
        if c not in rank:
            req = pack.competencies[c].requires
            rank[c] = 0 if not req else 1 + max(depth(r) for r in req)
        return rank[c]

    for c in pack.competencies:
        depth(c)
    return rank


def recommend(pack: Pack, diags: dict, tried: dict[str, list[str]], done_activities: set[str]) -> list[Decision]:
    rank = topo_rank(pack)
    active = [d for d in diags.values() if d.status in ("open", "confirmed")]
    active.sort(key=lambda d: (min(rank[c] for c in pack.misconceptions[d.misconception].competencies),
                               CONF_ORDER[d.confidence]))
    out: list[Decision] = []
    for d in active:
        m = d.misconception
        mlabel = pack.misconceptions[m].label
        if d.confidence == "high":
            options = sorted([pack.interventions[i] for i in pack.misconceptions[m].interventions
                              if i not in tried.get(m, [])], key=lambda i: i.priority)
            if len(tried.get(m, [])) >= 2 or not options:
                out.append(Decision(m, "escalate_to_teacher", rule="tutor_policy#4",
                                    rationale=f"Deux interventions sans succès sur « {mlabel} » : "
                                              "signalé à l'enseignant."))
            else:
                i = options[0]
                out.append(Decision(m, "intervention", intervention=i.id, rule="tutor_policy#2",
                                    rationale=f"Hypothèse confirmée ({len(d.occurrences)} occurrences) : "
                                              f"on remédie directement avec « {i.label} »."))
        else:
            cands = sorted([a for a in pack.activities.values()
                            if m in a.discriminates and a.id not in done_activities],
                           key=lambda a: (ROLE_ORDER.get(a.role, 9), a.id))
            if cands:
                a = cands[0]
                out.append(Decision(m, "discriminating_activity", activity=a.id, rule="tutor_policy#1",
                                    rationale="Une seule occurrence : on vérifie l'hypothèse avec une "
                                              f"question discriminante ({a.id}) avant de remédier."))
            else:
                out.append(Decision(m, "ask_teacher", rule="tutor_policy#1",
                                    rationale="Aucune activité discriminante disponible : "
                                              "avis de l'enseignant demandé."))
    return out
