"""Rejeu déterministe des traces d'un élève : analyses, preuves, diagnostics, maîtrise, tuteur.

`StudentTimeline` est la mécanique centrale de NEORYS. Elle ne dépend ni de la base de données,
ni d'un chapitre particulier : elle consomme un `Pack` (référentiel), un moteur de domaine et des
traces, et produit des données dérivées toujours recalculables (principe 2 du modèle de données).

Le service de persistance (app/services/pipeline.py) l'utilise pour remplir la base ; les tests
l'utilisent directement pour vérifier qu'elle reproduit data/demo/expected_states.yaml.
"""
from __future__ import annotations

import copy
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.core.evidence import EvidenceItem, evidences_for
from app.core.mastery import MasteryResult, mastery_state
from app.core.tutor import Decision, recommend
from app.domain_engines import Analysis, Response, get_engine
from app.packs.schema import Pack


@dataclass
class TraceInput:
    id: str
    session: str
    activity: str
    """Code de l'activité ou de la question d'évaluation."""
    response: Response
    occurred_at: Any = None
    via_intervention: str | None = None
    hint_level: int = 0
    """Indice le plus précis reçu pendant l'essai (0 = sans aide, 4 = exemple semblable)."""
    hint_count: int = 0


@dataclass
class Transition:
    from_status: str | None
    to_status: str
    session: str
    event: str
    rule: str


@dataclass
class DiagnosticState:
    misconception: str
    status: str
    confidence: str
    occurrences: list[str]
    opened_in: str
    interventions: list[str] = field(default_factory=list)
    resolving_since: str | None = None
    supporting: list[str] = field(default_factory=list)
    """Traces qui contredisent l'hypothèse (réussites sur une activité discriminante)."""
    contradicting: list[str] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)

    def set_status(self, status: str, session: str, event: str, rule: str) -> None:
        if status != self.status:
            self.transitions.append(Transition(self.status, status, session, event, rule))
            self.status = status

    def as_expected(self) -> dict:
        d = {"misconception": self.misconception, "status": self.status, "confidence": self.confidence,
             "occurrences": list(self.occurrences), "opened_in": self.opened_in,
             "interventions": list(self.interventions)}
        if self.resolving_since:
            d["resolving_since"] = self.resolving_since
        return d


@dataclass
class ProcessedTrace:
    trace: TraceInput
    analysis: Analysis
    evidence: list[EvidenceItem]


@dataclass
class SessionSnapshot:
    session: str
    mastery: dict[str, MasteryResult]
    evidence_count: dict[str, int]
    diagnostics: list[DiagnosticState]
    decisions: list[Decision]

    def as_expected(self) -> dict:
        return {
            "mastery": {c: m.state for c, m in self.mastery.items()},
            "evidence_count": dict(self.evidence_count),
            "diagnostics": [d.as_expected() for d in self.diagnostics],
            "next_actions": [d.as_expected() for d in self.decisions],
        }


class StudentTimeline:
    def __init__(self, pack: Pack):
        self.pack = pack
        self.engine = get_engine(pack.manifest.domain_engine.id)
        self.evidence: dict[str, list[EvidenceItem]] = defaultdict(list)
        self.diags: dict[str, DiagnosticState] = {}
        self.tried: dict[str, list[str]] = defaultdict(list)
        self.done_activities: set[str] = set()
        self.verif_progress: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.processed: list[ProcessedTrace] = []
        self.snapshots: list[SessionSnapshot] = []

    # ------------------------------------------------------------------ une trace
    def process(self, tr: TraceInput) -> ProcessedTrace:
        pack = self.pack
        act = pack.activity_or_item(tr.activity)
        res = self.engine.analyze(act, tr.response, pack.misconceptions_for(act))
        self.done_activities.add(act.id)
        evs = evidences_for(tr.id, tr.session, act, res, pack.misconceptions, pack.policy, tr.hint_level)
        for e in evs:
            self.evidence[e.competency].append(e)
        self._update_diagnostics(tr, act, res)
        p = ProcessedTrace(tr, res, evs)
        self.processed.append(p)
        return p

    def _update_diagnostics(self, tr: TraceInput, act, res: Analysis) -> None:
        sid = tr.session
        mis = res.misconception
        if mis:
            d = self.diags.get(mis)
            if d is None or d.status == "rejected":
                conf = "low" if res.detector == "answer_signature" else "medium"
                d = DiagnosticState(mis, "open", conf, [tr.id], sid)
                d.transitions.append(Transition(None, "open", sid, tr.id, f"detector:{res.detector}"))
                self.diags[mis] = d
            else:
                d.occurrences.append(tr.id)
                d.confidence = "high"
                d.set_status("confirmed", sid, tr.id, "diagnostic_confidence.high")
            d.supporting.append(tr.id)
        via = tr.via_intervention
        if via and via not in {i for v in self.tried.values() for i in v}:
            for m in self.pack.interventions[via].targets:
                if m in self.diags:
                    self.tried[m].append(via)
                    self.diags[m].interventions.append(via)
        # Une réussite obtenue avec un indice décisif (la règle, un exemple...) ne suffit ni à écarter une
        # hypothèse, ni à valider une remédiation (mastery_policy.yaml, section hints).
        if res.core_correct and not mis and not self.pack.policy.assisted(tr.hint_level):
            targets = list(act.discriminates) + (self.pack.interventions[via].targets if via else [])
            for m in targets:
                d = self.diags.get(m)
                if not d:
                    continue
                if via and act.id in self.pack.interventions[via].verification:
                    self.verif_progress[(m, via)].add(act.id)
                    if self.verif_progress[(m, via)] >= set(self.pack.interventions[via].verification):
                        d.set_status("resolving", sid, tr.id, "tutor_policy#3")
                        d.resolving_since = sid
                elif d.status == "open" and not d.interventions and act.role in ("discriminating", "verification"):
                    d.contradicting.append(tr.id)
                    d.set_status("rejected", sid, tr.id, "diagnostic_status.rejected")
                elif d.status == "resolving" and sid != d.resolving_since and m in act.discriminates:
                    d.set_status("resolved", sid, tr.id, "diagnostic_status.resolved")

    # ------------------------------------------------------------------ fin de séance
    def _linked(self, competency: str, statuses: tuple[str, ...]) -> bool:
        return any(d.status in statuses and competency in self.pack.misconceptions[d.misconception].competencies
                   for d in self.diags.values())

    def mastery(self) -> dict[str, MasteryResult]:
        return {c: mastery_state(self.evidence[c], self.pack.policy,
                                 self._linked(c, ("open", "confirmed")), self._linked(c, ("resolving",)))
                for c in self.pack.competencies}

    def close_session(self, session: str) -> SessionSnapshot:
        snap = SessionSnapshot(
            session=session,
            mastery=self.mastery(),
            evidence_count={c: len(self.evidence[c]) for c in self.pack.competencies if self.evidence[c]},
            diagnostics=copy.deepcopy(list(self.diags.values())),
            decisions=recommend(self.pack, self.diags, self.tried, self.done_activities),
        )
        self.snapshots.append(snap)
        return snap


def replay_student(pack: Pack, traces: list[TraceInput], sessions: list[str]) -> StudentTimeline:
    """Rejoue les traces d'un élève séance par séance (ordre chronologique)."""
    tl = StudentTimeline(pack)
    for sid in sessions:
        for tr in sorted((t for t in traces if t.session == sid), key=lambda t: str(t.occurred_at)):
            tl.process(tr)
        tl.close_session(sid)
    return tl
