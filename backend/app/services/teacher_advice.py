"""Conseils à l'enseignant (lot S2 bis ; document de référence v1.3, section 9.6).

Détection PAR RÈGLES, sans modèle de langage, à partir des diagnostics déjà calculés :
  - erreur type partagée : part des élèves ACTIFS du cours (qui ont travaillé le chapitre) concernés par une
    erreur type persistante, au moins `teacher_advice.threshold` et au moins `teacher_advice.min_students` élèves ;
    persistante = hypothèse confirmée (ou en résolution, ou signalée), ou ouverte avec des preuves sur au moins
    deux exercices différents ;
  - exercice suspect : au moins 80 % d'échecs, avec au moins `min_students` élèves, sur un même exercice.
Une difficulté déjà prise en charge (aide acceptée) ou écartée ne redonne pas de conseil ; un conseil reporté
revient après 7 jours. Les aides proposées viennent du contenu VALIDÉ du chapitre.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.services.student_view import course_packs
from app.tenancy import settings as st

PERSISTENT = ("confirmed", "resolving", "escalated")
ACTIVITY_FAILURE_RATE = 0.8
POSTPONE_DAYS = 7
AIDS = ("reexpliquer", "exemple", "activite", "groupes", "remediation", "verifier")


def _active_students(db: Session, course: m.Course) -> set[uuid.UUID]:
    members = set(db.scalars(select(m.GroupMember.user_id).where(m.GroupMember.group_id == course.group_id)))
    worked = set(db.scalars(select(m.LearningEvent.student_id).where(m.LearningEvent.course_id == course.id)
                            .distinct()))
    return members & worked


def _concerned_by_misconception(db: Session, course: m.Course, active: set[uuid.UUID]) -> dict[uuid.UUID, set]:
    out: dict[uuid.UUID, set[uuid.UUID]] = {}
    diags = db.scalars(select(m.Diagnostic).where(m.Diagnostic.course_id == course.id,
                                                  m.Diagnostic.misconception_id.is_not(None),
                                                  m.Diagnostic.status.in_(("open", *PERSISTENT))))
    for d in diags:
        if d.student_id not in active:
            continue
        if d.status == "open":
            acts = db.scalar(select(func.count(func.distinct(m.LearningEvent.activity_id)))
                             .join(m.DiagnosticEvidence, m.DiagnosticEvidence.event_id == m.LearningEvent.id)
                             .where(m.DiagnosticEvidence.diagnostic_id == d.id,
                                    m.DiagnosticEvidence.stance == "supports"))
            if (acts or 0) < 2:
                continue
        out.setdefault(d.misconception_id, set()).add(d.student_id)
    return out


def _failing_activities(db: Session, course: m.Course, active: set[uuid.UUID]) -> dict[uuid.UUID, tuple]:
    """Exercice → (élèves qui l'ont tenté, élèves dont la dernière réponse est fausse)."""
    rows = db.execute(select(m.LearningEvent.activity_id, m.LearningEvent.student_id, m.ResponseAnalysis.correct,
                             m.LearningEvent.occurred_at)
                      .join(m.ResponseAnalysis, m.ResponseAnalysis.event_id == m.LearningEvent.id)
                      .where(m.LearningEvent.course_id == course.id)
                      .order_by(m.LearningEvent.occurred_at)).all()
    last: dict[tuple, bool] = {}
    for act, stu, ok, _ in rows:
        if stu in active:
            last[(act, stu)] = ok
    out: dict[uuid.UUID, tuple[set, set]] = {}
    for (act, stu), ok in last.items():
        tried, failed = out.setdefault(act, (set(), set()))
        tried.add(stu)
        if not ok:
            failed.add(stu)
    return out


def detect(db: Session, course: m.Course) -> list[dict]:
    """Difficultés partagées en ce moment (sans rien écrire)."""
    threshold = float(st.resolve(db, "teacher_advice.threshold", course.institution_id).value)
    min_students = int(st.resolve(db, "teacher_advice.min_students", course.institution_id).value)
    active = _active_students(db, course)
    if not active:
        return []
    pack_ids = [p.id for p in course_packs(db, course)]
    found = []
    for mis_id, students in _concerned_by_misconception(db, course, active).items():
        mis = db.get(m.Misconception, mis_id)
        share = len(students) / len(active)
        if mis is not None and mis.pack_id in pack_ids and share >= threshold and len(students) >= min_students:
            found.append({"kind": "misconception", "target_code": mis.code, "students": students, "share": share,
                          "active": len(active)})
    for act_id, (tried, failed) in _failing_activities(db, course, active).items():
        if len(tried) >= min_students and len(failed) / len(tried) >= ACTIVITY_FAILURE_RATE:
            act = db.get(m.Activity, act_id)
            if act is not None and act.pack_id in pack_ids:
                found.append({"kind": "activity", "target_code": act.code, "students": failed,
                              "share": len(failed) / len(tried), "active": len(tried)})
    return found


def current_share(db: Session, course: m.Course, adv: m.TeacherAdvice) -> float:
    for f in detect_all(db, course):
        if f["kind"] == adv.kind and f["target_code"] == adv.target_code:
            return f["share"]
    return 0.0


def detect_all(db: Session, course: m.Course) -> list[dict]:
    """Comme `detect`, sans les seuils : sert à mesurer l'effet d'une aide déjà lancée."""
    active = _active_students(db, course)
    if not active:
        return []
    out = []
    for mis_id, students in _concerned_by_misconception(db, course, active).items():
        mis = db.get(m.Misconception, mis_id)
        if mis is not None:
            out.append({"kind": "misconception", "target_code": mis.code, "share": len(students) / len(active)})
    for act_id, (tried, failed) in _failing_activities(db, course, active).items():
        act = db.get(m.Activity, act_id)
        if act is not None and tried:
            out.append({"kind": "activity", "target_code": act.code, "share": len(failed) / len(tried)})
    return out


def refresh(db: Session, course: m.Course) -> list[m.TeacherAdvice]:
    """Ouvre un conseil pour chaque difficulté détectée qui n'est pas déjà traitée ; met à jour les conseils
    ouverts (élèves concernés) et ferme ceux dont la difficulté a disparu sans décision."""
    now = datetime.now(UTC)
    existing = list(db.scalars(select(m.TeacherAdvice).where(m.TeacherAdvice.course_id == course.id)))
    found = {(f["kind"], f["target_code"]): f for f in detect(db, course)}
    by_target: dict[tuple, list[m.TeacherAdvice]] = {}
    for a in existing:
        by_target.setdefault((a.kind, a.target_code), []).append(a)
    for key, f in found.items():
        olds = by_target.get(key, [])
        live = [a for a in olds if a.status == "open"
                or a.status in ("accepted", "dismissed")
                or (a.status == "postponed" and a.postponed_until and a.postponed_until > now)]
        if live:
            for a in live:
                if a.status == "open":
                    a.students_at_open = sorted(str(s) for s in f["students"])
                    a.share_at_open = f["share"]
            continue
        db.add(m.TeacherAdvice(course_id=course.id, kind=f["kind"], target_code=f["target_code"], status="open",
                               share_at_open=f["share"], students_at_open=sorted(str(s) for s in f["students"])))
    for a in existing:
        if a.status == "open" and (a.kind, a.target_code) not in found:
            db.delete(a)  # la difficulté s'est résorbée avant que l'enseignant n'ait eu à décider
    db.flush()
    return list(db.scalars(select(m.TeacherAdvice).where(m.TeacherAdvice.course_id == course.id)
                           .order_by(m.TeacherAdvice.created_at)))


# --------------------------------------------------------------------------- aides proposées
def _names(db: Session, ids: list[str]) -> list[dict]:
    users = [db.get(m.User, uuid.UUID(i)) for i in ids]
    return [{"id": str(u.id), "name": u.pseudonym or u.display_name} for u in users if u is not None]


def _math(expr: str | None) -> str:
    """« -2*x < 6 » → « -2x < 6 » pour l'affichage."""
    import re

    return re.sub(r"(\d)\*([a-z(])", r"\1\2", expr or "")


def aids(db: Session, course: m.Course, adv: m.TeacherAdvice) -> dict:
    """Description de la difficulté et aides prêtes à l'emploi, tirées du contenu validé du chapitre."""
    pack_ids = [p.id for p in course_packs(db, course)]
    concerned = _names(db, adv.students_at_open)
    members = [db.get(m.User, u) for u in db.scalars(select(m.GroupMember.user_id)
                                                      .where(m.GroupMember.group_id == course.group_id))]
    others = [{"id": str(u.id), "name": u.pseudonym or u.display_name} for u in members
              if u is not None and str(u.id) not in adv.students_at_open]
    if adv.kind == "activity":
        act = db.scalar(select(m.Activity).where(m.Activity.code == adv.target_code, m.Activity.pack_id.in_(pack_ids)))
        return {"title": f"Presque tous les élèves échouent à l'exercice « {act.title or act.code} »",
                "detail": act.statement, "concerned": concerned, "others": others,
                "aids": [{"id": "verifier", "label": "Vérifier l'exercice",
                          "content": "Relire l'énoncé, la réponse attendue et les indices : quand presque toute la "
                                     "classe échoue au même exercice, l'exercice est souvent en cause.",
                          "expected": act.expected_solution}]}
    mis = db.scalar(select(m.Misconception).where(m.Misconception.code == adv.target_code,
                                                  m.Misconception.pack_id.in_(pack_ids)))
    out = {"title": mis.label, "detail": mis.description, "concerned": concerned, "others": others, "aids": []}
    if mis.likely_cause or mis.example_from:
        contre = f" Contre-exemple : « {_math(mis.example_from)} » ne donne pas « {_math(mis.example_to)} »." \
            if mis.example_from and mis.example_to else ""
        out["aids"].append({"id": "reexpliquer", "label": "Réexpliquer autrement",
                            "content": f"{mis.likely_cause}{contre}".strip()})
    interventions = list(db.scalars(select(m.Intervention).join(
        m.InterventionTarget, m.InterventionTarget.intervention_id == m.Intervention.id)
        .where(m.InterventionTarget.misconception_id == mis.id).order_by(m.Intervention.priority)))
    for iv in interventions[:1]:
        acts = list(db.scalars(select(m.Activity).join(m.InterventionActivity,
                                                       m.InterventionActivity.activity_id == m.Activity.id)
                               .where(m.InterventionActivity.intervention_id == iv.id)
                               .order_by(m.InterventionActivity.order)))
        out["aids"].append({"id": "exemple", "label": "Exemple travaillé",
                            "content": iv.explanation or iv.label,
                            "activities": [{"code": a.code, "statement": a.statement} for a in acts[:2]]})
    flash = list(db.scalars(select(m.Activity).join(m.ActivityDiscriminates,
                                                    m.ActivityDiscriminates.activity_id == m.Activity.id)
                            .where(m.ActivityDiscriminates.misconception_id == mis.id)
                            .order_by(m.ActivityDiscriminates.order).limit(3)))
    if flash:
        out["aids"].append({"id": "activite", "label": "Activité flash en classe (5 à 10 min)",
                            "content": "Questions qui font apparaître l'erreur : à projeter, réponse à main levée "
                                       "ou sur l'ardoise, puis correction collective.",
                            "activities": [{"code": a.code, "statement": a.statement} for a in flash]})
    out["aids"].append({"id": "groupes", "label": "Groupes de besoin",
                        "content": f"Reprendre avec vous : {len(concerned)} élève(s). En autonomie ou en tutorat entre "
                                   f"pairs : {len(others)} élève(s).",
                        "groups": {"avec_enseignant": concerned, "autonomie": others}})
    if interventions:
        out["aids"].append({"id": "remediation", "label": "Remédiation pour les élèves concernés",
                            "content": f"Assigner « {interventions[0].label} » aux {len(concerned)} élèves concernés : "
                                       "elle leur sera proposée en premier dans « Ta prochaine étape »."})
    cap = db.scalar(select(m.Capsule).where(m.Capsule.target_code == mis.code, m.Capsule.status == "validated",
                                            m.Capsule.pack_id.in_(pack_ids)).limit(1))
    if cap is not None:
        out["capsule"] = {"id": str(cap.id), "title": cap.title}
    return out


def decide(db: Session, course: m.Course, adv: m.TeacherAdvice, decision: str, user: m.User, aid: str | None,
           note: str | None) -> int:
    """Accepter (avec l'aide choisie), reporter ou écarter. « remediation » assigne la remédiation de l'erreur
    type aux élèves concernés. Renvoie le nombre d'élèves à qui une remédiation a été assignée."""
    now = datetime.now(UTC)
    adv.decided_at, adv.decided_by, adv.note = now, user.id, note
    assigned = 0
    if decision == "accept":
        if aid not in AIDS:
            raise ValueError("Aide inconnue")
        adv.status, adv.aid = "accepted", aid
        adv.share_at_decision = current_share(db, course, adv)
        if aid == "remediation" and adv.kind == "misconception":
            pack_ids = [p.id for p in course_packs(db, course)]
            mis = db.scalar(select(m.Misconception).where(m.Misconception.code == adv.target_code,
                                                          m.Misconception.pack_id.in_(pack_ids)))
            iv_id = db.scalar(select(m.InterventionTarget.intervention_id)
                              .where(m.InterventionTarget.misconception_id == mis.id).limit(1))
            for sid in adv.students_at_open:
                diag = db.scalar(select(m.Diagnostic).where(m.Diagnostic.student_id == uuid.UUID(sid),
                                                            m.Diagnostic.course_id == course.id,
                                                            m.Diagnostic.misconception_id == mis.id)
                                 .order_by(m.Diagnostic.opened_at.desc()).limit(1))
                db.add(m.Recommendation(student_id=uuid.UUID(sid), diagnostic_id=diag.id if diag else None,
                                        action="intervention", intervention_id=iv_id, policy_rule="teacher_advice",
                                        rationale="Aide choisie par l'enseignant pour la classe.",
                                        decided_by=f"teacher:{user.id}"))
                assigned += 1
    elif decision == "postpone":
        adv.status, adv.postponed_until = "postponed", now + timedelta(days=POSTPONE_DAYS)
    elif decision == "dismiss":
        adv.status = "dismissed"
    else:
        raise ValueError("Décision inconnue")
    db.add(m.AuditLog(actor=f"user:{user.id}", action=f"advice.{decision}", object_type="course",
                      object_id=course.id, details={"target": adv.target_code, "aid": aid, "assigned": assigned}))
    db.flush()
    return assigned


def demo(db: Session, course_code: str = "CRS-MATH-3A") -> list[str]:
    """Prépare la démo des conseils : deux élèves sur trois gardent l'erreur M02 (sens de l'inégalité).

    Abaisse aussi les seuils de l'établissement (2 élèves, 50 %), la classe de démo n'ayant que 3 élèves.
    `reset-demo` remet la démo dans son état d'origine.
    """
    crs = db.scalar(select(m.Course).where(m.Course.code == course_code))
    mis = db.scalar(select(m.Misconception).where(m.Misconception.code == "M02"))
    a = db.scalar(select(m.User).where(m.User.code == "U-S-A"))
    if crs is None or mis is None or a is None:
        raise LookupError("Démo introuvable : lancez d'abord `python -m app.cli reset-demo`.")
    for d in db.scalars(select(m.Diagnostic).where(m.Diagnostic.misconception_id == mis.id)):
        d.status = "confirmed"
    if not db.scalar(select(m.Diagnostic).where(m.Diagnostic.student_id == a.id,
                                                m.Diagnostic.misconception_id == mis.id)):
        db.add(m.Diagnostic(student_id=a.id, course_id=crs.id, misconception_id=mis.id, status="confirmed",
                            confidence="high"))
    st.put(db, "institution", str(crs.institution_id), "teacher_advice.min_students", 2)
    st.put(db, "institution", str(crs.institution_id), "teacher_advice.threshold", 0.5)
    db.commit()
    n = len(detect(db, crs))
    return [f"Démo des conseils prête : {n} difficulté(s) partagée(s) sur {crs.code}.",
            "Connectez-vous avec l'enseignant « martin » (mot de passe « demo ») puis ouvrez « Mes classes »."]
