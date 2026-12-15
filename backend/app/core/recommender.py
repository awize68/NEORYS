"""Recommandation de l'exercice suivant : DÉTERMINISTE, dans le catalogue validé, toujours justifiée.

Deux couches, dans cet ordre :

  1. remédiation : une décision ouverte du tuteur (`core/tutor.recommend`, rejouée par le pipeline et
     stockée dans `recommendation`) passe avant tout. Activité discriminante pour vérifier une hypothèse,
     ou activités d'une intervention. Les décisions « signalé au professeur » ne donnent pas d'exercice.
  2. progression (aucune difficulté ouverte) : la compétence la plus en amont du graphe `requires` qui n'est
     pas maîtrisée et dont les compétences requises sont au moins « en cours » ; parmi ses activités non
     faites, la difficulté adaptée à l'état, puis une activité discriminante quand l'élève approche de la
     maîtrise (la maîtrise exige une preuve forte, voir core/mastery.py).

Deux règles s'ajoutent à ces couches (sans tâche de plus pour l'enseignant) :

  * remontée aux prérequis (prereq#1, prereq#2) : quand l'élève bloque sur une compétence (fragile, avec au
    moins deux erreurs récentes), le moteur remonte vers les prérequis de 5e ou de 4e de cette compétence et des
    erreurs types qui la visent (prerequisites.yaml). Un exercice de rappel vérifie le prérequis ; si la lacune se
    confirme, des exercices de remédiation la reprennent, avant de revenir au chapitre. Ces rappels ne touchent
    ni la maîtrise du chapitre ni les diagnostics.
  * capsules interactives (capsule#1, capsule#2) : une capsule validée n'est proposée que dans deux cas
    opportuns, jamais pour un simple exercice raté : un prérequis dont la lacune vient d'être confirmée par un
    rappel raté (capsule#1), ou une erreur type qui a résisté à la remédiation et a été signalée au professeur
    (capsule#2). Au plus une capsule par jour ; une capsule réussie ne revient pas ; une capsule « à reprendre »
    revient une fois, à la date de révision qu'elle a fixée.
  * exercices « confiance » (confidence#1) : environ 3 exercices conseillés sur 10 portent sur une compétence
    déjà maîtrisée, pour que l'élève ne soit pas confronté qu'à ses difficultés. Une séquence de remédiation
    déjà commencée n'est jamais interrompue.

Chaque proposition porte deux justifications : pour l'enseignant (codes, règle) et pour l'élève (sans code,
sans nommer d'hypothèse de difficulté : l'élève ne voit pas les diagnostics bruts, cahier des charges §2).
Plus tard, un modèle appris (BKT, IRT…) pourra remplacer le score de la couche 2 sans changer cette interface.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

from app.core.tutor import topo_rank
from app.packs.schema import Activity, Pack

STATE_FR = {"not_observed": "pas encore observée", "fragile": "fragile", "in_progress": "en cours",
            "mastered": "maîtrisée"}
TARGET_DIFFICULTY = {"not_observed": 1, "fragile": 1, "in_progress": 2}
PROGRESS_ROLES = ("practice", "discriminating")
CONFIDENCE_SHARE = 0.3
"""Part des exercices conseillés qui portent sur une compétence déjà maîtrisée (ratio 70/30)."""
CONFIDENCE_TARGET_DIFFICULTY = 2
CAPSULE_MAX_ATTEMPTS = 2
"""Une capsule « à reprendre » revient une fois ; ensuite on n'insiste plus avec le même format."""
BLOCKED_SETBACKS = 2
"""Une compétence fragile avec au moins ce nombre d'erreurs récentes est « bloquante » : on remonte aux prérequis."""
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
    started: bool = False
    """L'élève a déjà fait une activité proposée par cette décision (statut « présentée »)."""


@dataclass
class CapsuleOffer:
    """Capsule VALIDÉE disponible pour l'élève, avec ce qu'il en a déjà fait."""

    id: str
    title: str
    target_kind: Literal["prerequisite", "misconception"]
    target: str
    decisions: list[str] = field(default_factory=list)
    """Verdicts de ses passages, dans l'ordre (valide, consolidation, remediation)."""
    next_review: date | None = None
    """Date de révision fixée par le dernier passage."""

    def due(self, today: date) -> bool:
        if not self.decisions:
            return True
        if self.decisions[-1] != "remediation" or len(self.decisions) >= CAPSULE_MAX_ATTEMPTS:
            return False
        return self.next_review is None or self.next_review <= today


@dataclass
class NextStep:
    kind: Literal["remediation", "prerequisite", "capsule", "confidence", "progress", "teacher", "done"]
    activity: str | None
    competency: str | None
    rule: str
    rationale: str
    """Pour l'enseignant : codes, règle, état."""
    student_message: str
    """Pour l'élève : « Pourquoi cet exercice ? »."""
    misconception: str | None = None
    alternatives: list[str] | None = None
    prerequisite: str | None = None
    """Prérequis d'une classe antérieure travaillé par l'exercice (règles prereq#…)."""
    capsule: str | None = None
    """Capsule interactive proposée (règles capsule#…) ; `activity` est alors vide."""
    capsule_title: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _main(act: Activity) -> list[str]:
    return [k.id for k in act.competencies if k.role == "main"]


def _label(pack: Pack, c: str) -> str:
    comp = pack.competencies[c]
    return comp.student_label or comp.label


def _remediation(pack: Pack, recos: list[OpenRemediation], done: set[str],
                 started_only: bool = False) -> NextStep | None:
    """`started_only` : seulement une intervention dont l'élève a déjà commencé la séquence."""
    for r in recos:
        if started_only and not (r.action == "intervention" and r.started):
            continue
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


def prerequisite_state(results: list[bool]) -> Literal["unchecked", "gap", "repairing", "ok"]:
    """État d'un prérequis d'après les rappels faits, dans l'ordre (True : réussi sans indice décisif).

    ok : réussi du premier coup, ou deux réussites de suite après la dernière erreur ; gap : dernière réponse
    fausse ; repairing : réussi depuis la dernière erreur, mais pas encore deux fois."""
    if not results:
        return "unchecked"
    if not results[-1]:
        return "gap"
    if all(results):
        return "ok"
    last_error = max(i for i, r in enumerate(results) if not r)
    return "ok" if len(results) - last_error - 1 >= 2 else "repairing"


def _blocked(pack: Pack, mastery: dict[str, str], setbacks: dict[str, int]) -> list[str]:
    rank = topo_rank(pack)
    return sorted((c for c in pack.competencies
                   if mastery.get(c) == "fragile" and setbacks.get(c, 0) >= BLOCKED_SETBACKS),
                  key=lambda c: (rank[c], c))


def _prerequisite(pack: Pack, mastery: dict[str, str], done: set[str], setbacks: dict[str, int],
                  prereq_results: dict[str, list[bool]], recos: list[OpenRemediation],
                  capsule: Callable[[str, str], CapsuleOffer | None] = lambda k, t: None) -> NextStep | None:
    """Remontée dans le graphe vers les classes précédentes, pour une compétence bloquante."""
    for c in _blocked(pack, mastery, setbacks):
        # D'abord les prérequis liés à une erreur type en cours sur cette compétence (plus précis), puis ceux
        # de la compétence elle-même.
        linked = [p for r in recos if r.misconception in pack.misconceptions
                  and c in pack.misconceptions[r.misconception].competencies
                  for p in pack.misconceptions[r.misconception].related_prerequisites]
        for p in dict.fromkeys([*linked, *pack.competencies[c].prerequisites]):
            if p not in pack.prerequisites:
                continue
            state = prerequisite_state(prereq_results.get(p, []))
            if state == "ok":
                continue
            pre = pack.prerequisites[p]
            level = f"de {pre.level}" if pre.level else "d'une classe précédente"
            comp_label = _label(pack, c).rstrip(" .")
            offer = capsule("prerequisite", p) if state == "gap" else None
            if offer:
                return NextStep(
                    "capsule", None, c, "capsule#1",
                    f"{c} bloquée et lacune confirmée sur le prérequis {level} {p} « {pre.label} » (rappel raté) : "
                    f"capsule interactive {offer.id}" + (" (deuxième passage, à la date de révision)."
                                                          if offer.decisions else "."),
                    f"Une capsule de quelques minutes pour reprendre « {pre.label} » ({level.removeprefix('de ')}). "
                    f"Ça t'aidera pour « {comp_label} ».",
                    prerequisite=p, capsule=offer.id, capsule_title=offer.title)
            first = ("practice", "remediation") if state == "unchecked" else ("remediation", "practice")
            cands = sorted((a for a in pack.activities.values()
                            if a.prerequisite == p and a.id not in done and playable(a)),
                           key=lambda a: (first.index(a.role) if a.role in first else 9, a.difficulty or 1, a.id))
            if not cands:
                continue
            act = cands[0]
            mis = [m for m in dict.fromkeys(r.misconception for r in recos) if m in pack.misconceptions
                   and p in pack.misconceptions[m].related_prerequisites]
            via = f" (erreur type liée : {', '.join(mis)})" if mis else ""
            if state == "unchecked":
                rule = "prereq#1"
                teacher = (f"{c} bloquée ({STATE_FR['fragile']}, {setbacks.get(c, 0)} erreurs récentes) : on vérifie "
                           f"le prérequis {level} {p} « {pre.label} »{via} avec {act.id}.")
                student = (f"Petit rappel {level} : « {pre.label} ». Cette méthode sert pour « {comp_label} » : "
                           "on vérifie qu'elle est bien en place.")
            else:
                rule = "prereq#2"
                teacher = (f"{c} bloquée ; prérequis {level} {p} « {pre.label} » "
                           f"{'non acquis' if state == 'gap' else 'en cours de reprise'}{via} : remédiation {act.id}.")
                student = (f"On reprend une base {level} : « {pre.label} ». Une fois en place, « {comp_label} » "
                           "sera plus facile.")
            return NextStep("prerequisite", act.id, c, rule, teacher, student, prerequisite=p,
                            alternatives=[a.id for a in cands[1:3]])
    return None


def _escalated_capsule(pack: Pack, recos: list[OpenRemediation],
                       capsule: Callable[[str, str], CapsuleOffer | None]) -> NextStep | None:
    """Erreur type qui a résisté à la remédiation (signalée au professeur) : une capsule validée sur cette erreur
    donne à l'élève une autre façon de la travailler, en attendant le professeur."""
    for r in recos:
        if r.action not in ("escalate_to_teacher", "ask_teacher") or not r.misconception:
            continue
        offer = capsule("misconception", r.misconception)
        if offer:
            mis = pack.misconceptions.get(r.misconception)
            comps = mis.competencies if mis else []
            again = " (deuxième passage, à la date de révision)." if offer.decisions else "."
            return NextStep(
                "capsule", None, comps[0] if comps else None, "capsule#2",
                f"Erreur type {r.misconception} signalée au professeur après la remédiation : capsule interactive "
                f"{offer.id} en attendant{again}",
                "Une capsule de quelques minutes pour revoir une méthode autrement, avec des exemples et un quiz.",
                misconception=r.misconception, capsule=offer.id, capsule_title=offer.title)
    return None


def _confidence_turn(pack: Pack, done: set[str], share: float) -> bool:
    """Le prochain exercice est-il un exercice « confiance » ? Réparti régulièrement : avec 30 %, les 4e, 7e et
    10e exercices de chaque dizaine (le compte porte sur les exercices déjà faits dans « M'exercer »)."""
    if share <= 0:
        return False
    n = sum(1 for a in done if a in pack.activities and playable(pack.activities[a]))
    return math.floor((n + 1) * share + 1e-9) > math.floor(n * share + 1e-9)


def _confidence(pack: Pack, mastery: dict[str, str], done: set[str]) -> NextStep | None:
    """Un exercice faisable, pas encore fait, sur une compétence maîtrisée : la plus avancée du chapitre, à une
    difficulté moyenne. L'élève y montre ce qu'il sait déjà faire."""
    rank = topo_rank(pack)
    mastered = [c for c in pack.competencies if mastery.get(c) == "mastered"]
    cands = [(a, c) for a in pack.activities.values() if a.id not in done and a.role in PROGRESS_ROLES
             and playable(a) for c in _main(a)[:1] if c in mastered and all(mastery.get(k) == "mastered"
                                                                            for k in _main(a))]
    if not cands:
        return None
    cands.sort(key=lambda ac: (-rank[ac[1]], abs((ac[0].difficulty or 1) - CONFIDENCE_TARGET_DIFFICULTY),
                               ac[0].id))
    act, c = cands[0]
    label = _label(pack, c).rstrip(" .")
    return NextStep("confidence", act.id, c, "confidence#1",
                    f"Exercice « confiance » (environ {round(CONFIDENCE_SHARE * 100)} % des exercices conseillés) : "
                    f"{c} {STATE_FR['mastered']}, {act.id} de difficulté {act.difficulty}.",
                    f"Tu sais déjà faire : « {label} ». Un exercice pour le montrer, avant de continuer.",
                    alternatives=[a.id for a, _ in cands[1:3]])


def next_step(pack: Pack, mastery: dict[str, str], done: set[str],
              recos: list[OpenRemediation] | None = None, *, setbacks: dict[str, int] | None = None,
              prereq_results: dict[str, list[bool]] | None = None,
              confidence_share: float = CONFIDENCE_SHARE, capsules: list[CapsuleOffer] | None = None,
              capsule_today: bool = False, today: date | None = None) -> NextStep:
    """Exercice suivant pour un élève. `mastery` : état par compétence ; `done` : activités déjà faites ;
    `setbacks` : erreurs récentes par compétence ; `prereq_results` : rappels de prérequis faits, dans l'ordre
    (True : réussi sans indice décisif) ; `capsules` : capsules validées du chapitre et ce que l'élève en a fait ;
    `capsule_today` : l'élève a déjà fait une capsule aujourd'hui (pas deux le même jour)."""
    recos = recos or []
    today = today or date.today()
    by_target = {(c.target_kind, c.target): c for c in capsules or []}

    def capsule(kind: str, target: str) -> CapsuleOffer | None:
        c = None if capsule_today else by_target.get((kind, target))
        return c if c and c.due(today) else None

    setbacks = setbacks or {}
    prereq_results = prereq_results or {}
    # 1. une séquence de remédiation déjà commencée va jusqu'au bout
    step = _remediation(pack, recos, done, started_only=True)
    # 2. environ 30 % d'exercices « confiance » sur des compétences maîtrisées
    if not step and _confidence_turn(pack, done, confidence_share):
        step = _confidence(pack, mastery, done)
    # 3. remontée aux prérequis des classes précédentes (capsule si la lacune est confirmée) ; 4. capsule sur une
    # erreur type qui a résisté à la remédiation ; 5. remédiation ; 6. progression
    step = (step or _prerequisite(pack, mastery, done, setbacks, prereq_results, recos, capsule)
            or _escalated_capsule(pack, recos, capsule)
            or _remediation(pack, recos, done) or _progression(pack, mastery, done))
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
