"""Accompagnement APRÈS UN CONTRÔLE : le tuteur se concentre sur les lacunes que le contrôle a révélées.

Les deux modes du tuteur (docs/27-tuteur-deux-modes.md) :

* **Après le cours** (« S'exercer » d'un chapitre, `/api/students/me/next`) : préparation et entraînement. Le
  recommandeur fait avancer l'élève dans la progression du chapitre, avec des exercices « confiance » sur ce qu'il
  sait déjà (core/recommender.py).
* **Après un contrôle** (note sous le seuil, ce module) : pas de progression ni d'exercice « confiance ». Le
  parcours ne porte que sur les compétences du contrôle qui posent problème, et sur les erreurs types que l'élève
  a déjà montrées sur ces compétences.

Pour chaque compétence évaluée par le contrôle (deux au plus) :

1. **Où est la lacune ?** Une compétence déjà maîtrisée en exercice n'est pas retravaillée (« point fort »),
   sauf si toutes le sont : la note contredit alors le tuteur, et toutes sont reprises en conditions de contrôle.
2. **D'où vient l'erreur ?**
   - erreur type en cours (diagnostic ouvert ou confirmé) : les exercices de l'intervention prévue par le
     chapitre (« on reprend ton erreur pas à pas ») ;
   - erreur type déjà corrigée par le passé : un exercice qui la fait ressortir, pour voir si elle revient ;
   - rien de connu : un exercice « discriminant », qui distingue les erreurs types de cette compétence.
3. **Un entraînement** de difficulté adaptée, puis **une vérification** comme au contrôle (exercice de
   vérification du chapitre, ou le plus difficile).

Tout est DÉTERMINISTE et choisi dans le catalogue validé du chapitre. L'élève ne voit pas le nom des erreurs
types (cahier des charges §2) : seulement le rôle de chaque étape.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.packs.schema import Activity, Pack

ORDER = {"fragile": 0, "in_progress": 1, "not_observed": 2, "mastered": 3}
ACTIVE = ("open", "confirmed", "resolving")
PAST = ("resolved", "escalated")
STEPS_PER_COMPETENCY = 4


def student_misconceptions(db: Session, student: m.User, course: m.Course) -> dict[str, str]:
    """Erreurs types de l'élève dans ce cours : code → « active » (en cours) ou « past » (déjà corrigée)."""
    out: dict[str, str] = {}
    rows = db.execute(select(m.Misconception.code, m.Diagnostic.status)
                      .join(m.Misconception, m.Misconception.id == m.Diagnostic.misconception_id)
                      .where(m.Diagnostic.student_id == student.id, m.Diagnostic.course_id == course.id))
    for code, status in rows:
        if status in ACTIVE:
            out[code] = "active"
        elif status in PAST:
            out.setdefault(code, "past")
    return out


def gaps(keys: list[str], states: dict[str, str]) -> tuple[list[str], list[str], bool]:
    """(compétences à retravailler dans l'ordre, points forts, la note contredit le tuteur)."""
    ordered = sorted(keys, key=lambda k: ORDER.get(states.get(k, "not_observed"), 2))
    weak = [k for k in ordered if states.get(k) != "mastered"]
    strong = [k for k in ordered if states.get(k) == "mastered"]
    if not weak:  # tout est maîtrisé en exercice, et pourtant la note est basse : on reprend tout
        return ordered, [], True
    return weak, strong, False


def _playable(pack: Pack, code: str) -> Activity | None:
    from app.core.recommender import playable

    a = pack.activities.get(code)
    return a if a is not None and playable(a) else None


def steps_for(pack: Pack, comp: str, state: str, known: dict[str, str], used: set[str],
              *, contradicted: bool) -> list[dict[str, Any]]:
    """Étapes du parcours pour une compétence du chapitre (`comp` : code dans le pack, ex. « C3 »)."""
    on_comp = [a for a in pack.activities.values() if any(link.id == comp for link in a.competencies)]
    steps: list[dict[str, Any]] = []

    def add(kind: str, act: Activity | None, misconception: str | None = None) -> None:
        if act is None or act.id in used or len(steps) >= STEPS_PER_COMPETENCY:
            return
        used.add(act.id)
        steps.append({"kind": kind, "activity": act.id, "title": act.title or act.statement[:80],
                      "_misconception": misconception})

    mcs = [mc for mc in pack.misconceptions.values() if comp in mc.competencies]
    active = [mc for mc in mcs if known.get(mc.id) == "active"]
    past = [mc for mc in mcs if known.get(mc.id) == "past"]
    # 1. l'erreur type en cours : les exercices de l'intervention prévue (la plus prioritaire)
    for mc in active[:1]:
        inter = sorted((pack.interventions[i] for i in mc.interventions if i in pack.interventions),
                       key=lambda i: i.priority)
        for i in inter[:1]:
            for code in i.activities[:2]:
                add("target", _playable(pack, code), mc.id)
    # 2. une erreur type déjà corrigée : revient-elle ?
    if not active:
        for mc in past[:1]:
            cands = sorted((a for a in on_comp if mc.id in a.discriminates and _playable(pack, a.id)),
                           key=lambda a: (a.difficulty or 0, a.id))
            add("recheck", next((a for a in cands if a.id not in used), None), mc.id)
    # 3. rien de connu : un exercice qui fait ressortir l'erreur
    if not active and not any(s["kind"] == "recheck" for s in steps):
        cands = sorted((a for a in on_comp
                        if (a.role == "discriminating" or a.discriminates) and _playable(pack, a.id)),
                       key=lambda a: (a.difficulty or 0, a.id))
        add("diagnose", next((a for a in cands if a.id not in used), None))
    # 4. entraînement, difficulté adaptée (fragile : le plus simple ; sinon le niveau intermédiaire)
    practice = sorted((a for a in on_comp if a.role in ("practice", "remediation") and _playable(pack, a.id)
                       and a.id not in used), key=lambda a: (a.difficulty or 0, a.id))
    if practice:
        pick = practice[0] if state in ("fragile", "not_observed") and not contradicted \
            else practice[min(len(practice) - 1, len(practice) // 2)]
        add("practice", pick)
    if not steps:  # chapitre pauvre en exercices : au moins un entraînement avant la vérification
        easy = sorted((a for a in on_comp if _playable(pack, a.id) and a.id not in used),
                      key=lambda a: (a.difficulty or 0, a.id))
        add("practice", next(iter(easy), None))
    # 5. vérification comme au contrôle
    checks = sorted((a for a in on_comp if a.role == "verification" and _playable(pack, a.id) and a.id not in used),
                    key=lambda a: (-(a.difficulty or 0), a.id))
    rest = sorted((a for a in on_comp if _playable(pack, a.id) and a.id not in used),
                  key=lambda a: (-(a.difficulty or 0), a.id))
    add("check", next(iter(checks or rest), None))
    return steps


def next_out(plan: dict[str, Any], pack: Pack | None = None) -> dict[str, Any]:
    """Étape suivante du parcours après un contrôle, sous la forme de `/api/students/me/next` : c'est elle que le
    tuteur propose pendant ce parcours, à la place de la progression du chapitre."""
    from app.i18n.messages import tr

    nxt = plan.get("next")
    if nxt is None:
        return {"kind": "done", "activity": None, "title": None, "statement": None,
                "why": tr("remed.why.done"), "capsule": None, "mode": "after_test"}
    act = pack.activities.get(nxt["activity"]) if pack else None
    return {"kind": "remediation", "activity": nxt["activity"], "title": nxt["title"],
            "statement": act.statement if act else None, "why": tr(f"remed.why.{nxt['kind']}"),
            "capsule": None, "mode": "after_test", "step": nxt["kind"]}
