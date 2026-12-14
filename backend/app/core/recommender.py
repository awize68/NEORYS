"""Recommandation de l'exercice suivant : DÉTERMINISTE, dans le catalogue validé, toujours justifiée.

Deux couches, dans cet ordre :

  1. remédiation : une décision ouverte du tuteur (`core/tutor.recommend`, rejouée par le pipeline et
     stockée dans `recommendation`) passe avant tout. Activité discriminante pour vérifier une hypothèse,
     ou activités d'une intervention. Les décisions « signalé au professeur » ne donnent pas d'exercice.
  2. progression (aucune difficulté ouverte) : la compétence la plus en amont du graphe `requires` qui n'est
     pas maîtrisée et dont les compétences requises sont au moins « en cours » ; parmi ses activités non
     faites, la difficulté adaptée à l'état, puis une activité discriminante quand l'élève approche de la
     maîtrise (la maîtrise exige une preuve forte, voir core/mastery.py).

Chaque proposition porte deux justifications : pour l'enseignant (codes, règle) et pour l'élève (sans code,
sans nommer d'hypothèse de difficulté : l'élève ne voit pas les diagnostics bruts, cahier des charges §2).
Plus tard, un modèle appris (BKT, IRT…) pourra remplacer le score de la couche 2 sans changer cette interface.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

from app.core.tutor import topo_rank
from app.packs.schema import Activity, Pack

STATE_FR = {"not_observed": "pas encore observée", "fragile": "fragile", "in_progress": "en cours",
            "mastered": "maîtrisée"}
TARGET_DIFFICULTY = {"not_observed": 1, "fragile": 1, "in_progress": 2}
PROGRESS_ROLES = ("practice", "discriminating")
PLAYABLE_TYPES = ("equation", "inequation", "problem", "number_line")
"""Types d'activité que l'élève peut faire dans « M'exercer » : on ne conseille jamais un exercice qu'il ne peut
pas ouvrir (identification, vrai/faux, vérification… restent faits en classe ou en évaluation)."""


def playable(act: Activity) -> bool:
    return act.type in PLAYABLE_TYPES
"""Les activités de remédiation et de vérification restent réservées aux interventions."""


@dataclass
class OpenRemediation:
    """Décision ouverte du tuteur (ligne `recommendation` au statut proposée ou présentée)."""

    action: str
    misconception: str | None
    activity: str | None = None
    intervention: str | None = None
    rationale: str = ""


@dataclass
class NextStep:
    kind: Literal["remediation", "progress", "teacher", "done"]
    activity: str | None
    competency: str | None
    rule: str
    rationale: str
    """Pour l'enseignant : codes, règle, état."""
    student_message: str
    """Pour l'élève : « Pourquoi cet exercice ? »."""
    misconception: str | None = None
    alternatives: list[str] | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _main(act: Activity) -> list[str]:
    return [k.id for k in act.competencies if k.role == "main"]


def _label(pack: Pack, c: str) -> str:
    comp = pack.competencies[c]
    return comp.student_label or comp.label


def _remediation(pack: Pack, recos: list[OpenRemediation], done: set[str]) -> NextStep | None:
    for r in recos:
        if (r.action == "discriminating_activity" and r.activity and r.activity in pack.activities
                and playable(pack.activities[r.activity])):
            act = pack.activities[r.activity]
            return NextStep("remediation", act.id, (_main(act) or [None])[0], "tutor_policy#1",
                            f"Vérifier l'hypothèse {r.misconception} avec une question discriminante ({act.id}). "
                            + r.rationale,
                            "Cet exercice permet de vérifier une méthode que tu as utilisée récemment.",
                            misconception=r.misconception)
        if r.action == "intervention" and r.intervention in pack.interventions:
            itv = pack.interventions[r.intervention]
            todo = [a for a in [*itv.activities, *itv.verification]
                    if a in pack.activities and a not in done and playable(pack.activities[a])]
            if todo:
                act = pack.activities[todo[0]]
                step = "vérification" if act.id in itv.verification else "remédiation"
                return NextStep("remediation", act.id, (_main(act) or [None])[0], "tutor_policy#3",
                                f"Intervention {itv.id} « {itv.label} » en cours : activité de {step} {act.id}.",
                                "Cet exercice fait partie d'une petite séquence pour revoir une méthode pas à pas.",
                                misconception=r.misconception, alternatives=todo[1:])
    if any(r.action in ("escalate_to_teacher", "ask_teacher") for r in recos):
        return None  # pas d'exercice automatique pour cette difficulté ; la progression peut continuer
    return None


def _progression(pack: Pack, mastery: dict[str, str], done: set[str]) -> NextStep | None:
    rank = topo_rank(pack)
    ready = ("in_progress", "mastered")
    for c in sorted(pack.competencies, key=lambda c: (rank[c], c)):
        state = mastery.get(c, "not_observed")
        req = pack.competencies[c].requires
        if state == "mastered" or not all(mastery.get(r) in ready for r in req):
            continue
        cands = [a for a in pack.activities.values()
                 if a.id not in done and a.role in PROGRESS_ROLES and c in _main(a) and playable(a)]
        if not cands:
            continue
        target = TARGET_DIFFICULTY[state]
        # « en cours » : une activité discriminante réussie est la preuve forte qui manque pour « maîtrisée »
        prefer_disc = state == "in_progress"
        cands.sort(key=lambda a: (0 if prefer_disc and a.role == "discriminating" else 1,
                                  abs((a.difficulty or 1) - target), a.difficulty or 1, a.id))
        act = cands[0]
        req_txt = ", ".join(f"{r} {STATE_FR[mastery.get(r, 'not_observed')]}" for r in req) or "aucun prérequis"
        why_role = (" ; activité discriminante, pour obtenir la preuve forte exigée par la maîtrise"
                    if prefer_disc and act.role == "discriminating" else "")
        teacher = (f"{c} {STATE_FR[state]} ({req_txt}) : {act.id}, difficulté {act.difficulty} "
                   f"pour une cible {target}{why_role}.")
        label = _label(pack, c).rstrip(" .")
        if state == "not_observed":
            student = f"Nouvelle compétence : « {label} ». On commence par un exercice simple."
        elif state == "fragile":
            student = f"À consolider : « {label} ». Un exercice du même niveau pour reprendre la méthode."
        else:
            student = f"En bonne voie : « {label} ». Cet exercice peut confirmer que c'est acquis."
        return NextStep("progress", act.id, c, "progress#1", teacher, student,
                        alternatives=[a.id for a in cands[1:3]])
    return None


def _practice_more(pack: Pack, mastery: dict[str, str], done: set[str]) -> NextStep | None:
    """Plus rien de nouveau pour les compétences à travailler : on propose quand même un exercice faisable, pas
    encore fait, en commençant par la compétence la moins assurée et la plus en amont. L'élève n'est jamais
    devant « plus d'exercice » alors que la liste en contient."""
    rank = topo_rank(pack)
    order = {"fragile": 0, "in_progress": 1, "not_observed": 2, "mastered": 3}
    cands = [a for a in pack.activities.values()
             if a.id not in done and a.role in PROGRESS_ROLES and playable(a) and _main(a)]
    if not cands:
        return None

    def key(a: Activity):
        c = min(_main(a), key=lambda k: (order[mastery.get(k, "not_observed")], rank.get(k, 99), k))
        return (order[mastery.get(c, "not_observed")], rank.get(c, 99), a.difficulty or 1, a.id), c

    act = min(cands, key=lambda a: key(a)[0])
    c = key(act)[1]
    label = _label(pack, c).rstrip(" .")
    return NextStep("progress", act.id, c, "progress#more",
                    f"Plus d'activité nouvelle pour les compétences à travailler : entraînement sur {c} "
                    f"({STATE_FR[mastery.get(c, 'not_observed')]}) avec {act.id}.",
                    f"Pour garder la main : « {label} ».")


def next_step(pack: Pack, mastery: dict[str, str], done: set[str],
              recos: list[OpenRemediation] | None = None) -> NextStep:
    """Exercice suivant pour un élève. `mastery` : état par compétence ; `done` : activités déjà faites."""
    recos = recos or []
    step = _remediation(pack, recos, done) or _progression(pack, mastery, done)
    if step:
        return step
    if any(r.action in ("escalate_to_teacher", "ask_teacher") for r in recos):
        return NextStep("teacher", None, None, "tutor_policy#4",
                        "Difficulté signalée au professeur ; aucune activité automatique disponible.",
                        "Ton professeur va te proposer la suite.")
    if pack.competencies and all(mastery.get(c) == "mastered" for c in pack.competencies):
        return NextStep("done", None, None, "progress#done", "Toutes les compétences du chapitre sont maîtrisées.",
                        "Bravo : tu maîtrises tout le chapitre. Tu peux continuer à t'entraîner avec la liste.")
    step = _practice_more(pack, mastery, done)
    if step:
        return step
    return NextStep("teacher", None, None, "progress#none",
                    "Plus d'activité non faite pour les compétences à travailler : à compléter par le professeur.",
                    "Tu as fait tous les exercices conseillés : choisis-en un dans la liste pour t'entraîner encore.")
