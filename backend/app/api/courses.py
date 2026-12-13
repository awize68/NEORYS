"""Module 1 — Tableau de bord enseignant."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import (
    code_maps,
    course_pack_row,
    diagnostic_status_at,
    get_course,
    load_pack_cached,
    pick_session,
    profile_of,
    sessions_of,
    students_of,
)
from app.auth.deps import can_access_course, require_roles
from app.db import get_db

router = APIRouter(prefix="/api/courses", tags=["tableau de bord"])
ACTIVE = ("open", "confirmed", "resolving", "escalated")


@router.get("/{course_code}/dashboard")
def dashboard(course_code: str, session: str | None = Query(None), db: Session = Depends(get_db),
              user: m.User = Depends(require_roles("teacher", "admin"))):
    course = get_course(db, course_code)
    if not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    codes = code_maps(db, pack_row)
    sessions = sessions_of(db, course)
    current, upto = pick_session(sessions, session)

    students_out = []
    miscs: dict[str, dict] = defaultdict(lambda: {"students": set(), "occurrences": 0})
    decisions = []
    distribution = {c: defaultdict(int) for c in pack.competencies}
    for st in students_of(db, course):
        prof = profile_of(db, st, course)
        mastery = {c: "not_observed" for c in pack.competencies}
        if prof and current:
            for h in db.scalars(select(m.CompetencyMasteryHistory).where(
                    m.CompetencyMasteryHistory.profile_id == prof.id,
                    m.CompetencyMasteryHistory.session_id == current.id)):
                mastery[codes["competency"][h.competency_id]] = h.state
        for c, stt in mastery.items():
            distribution[c][stt] += 1

        diags_out = []
        for d in db.scalars(select(m.Diagnostic).where(m.Diagnostic.student_id == st.id,
                                                       m.Diagnostic.course_id == course.id)):
            status = diagnostic_status_at(db, d, upto)
            if status is None:
                continue
            mc = codes["misconception"].get(d.misconception_id)
            diags_out.append({"misconception": mc, "label": pack.misconceptions[mc].label if mc else d.free_label,
                              "status": status, "confidence": d.confidence})
        # occurrences d'erreurs types jusqu'à la séance choisie
        for a, _ev in db.execute(select(m.ResponseAnalysis, m.LearningEvent)
                                .join(m.LearningEvent, m.LearningEvent.id == m.ResponseAnalysis.event_id)
                                .where(m.LearningEvent.student_id == st.id, m.LearningEvent.course_id == course.id,
                                       m.LearningEvent.session_id.in_(upto),
                                       m.ResponseAnalysis.misconception_id.is_not(None))):
            mc = codes["misconception"][a.misconception_id]
            miscs[mc]["students"].add(st.pseudonym or st.display_name)
            miscs[mc]["occurrences"] += 1

        for r in db.scalars(select(m.Recommendation).where(m.Recommendation.student_id == st.id,
                                                           m.Recommendation.session_id.in_(upto))
                            .order_by(m.Recommendation.created_at)):
            d = db.get(m.Diagnostic, r.diagnostic_id)
            mc = codes["misconception"].get(d.misconception_id) if d else None
            ic, ac = codes["intervention"].get(r.intervention_id), codes["activity"].get(r.activity_id)
            decisions.append({
                "id": str(r.id), "student_id": str(st.id), "student": st.pseudonym or st.display_name,
                "misconception": mc, "misconception_label": pack.misconceptions[mc].label if mc else None,
                "confidence": d.confidence if d else None, "action": r.action,
                "intervention": ic, "intervention_label": pack.interventions[ic].label if ic else None,
                "activity": ac, "activity_label": pack.activity_or_item(ac).statement if ac else None,
                "rationale": r.rationale, "rule": r.policy_rule, "status": r.status, "outcome": r.outcome,
                "session": next((s.code for s in sessions if s.id == r.session_id), None)})

        attention = [d for d in diags_out if d["status"] in ("open", "confirmed", "escalated")]
        students_out.append({
            "id": str(st.id), "code": st.code, "name": st.display_name, "pseudonym": st.pseudonym,
            "mastery": mastery, "diagnostics": diags_out,
            "needs_attention": bool(attention) or any(v == "fragile" for v in mastery.values()),
            "attention_reasons": [f"{d['misconception']} {d['label']} ({d['status']})" for d in attention],
        })

    discriminating = {c: False for c in pack.competencies}
    for a in list(pack.activities.values()):
        if a.role == "discriminating":
            for link in a.competencies:
                discriminating[link.id] = True
    alerts = []
    for c in pack.competencies:
        if distribution[c]["not_observed"] == len(students_out) and students_out:
            msg = f"{c} n'a pas encore été observée."
            if not discriminating[c]:
                msg += f" Aucune activité discriminante n'existe pour {c}."
            alerts.append({"competency": c, "kind": "not_observed", "message": msg})

    return {
        "course": {"code": course.code, "label": course.label},
        "pack": {"code": pack_row.code, "version": pack_row.version, "title": pack_row.title},
        "sessions": [{"code": s.code, "label": s.label, "date": s.date} for s in sessions],
        "session": current.code if current else None,
        "competencies": [{"code": c.id, "label": c.label} for c in pack.competencies.values()],
        "students": students_out,
        "distribution": {c: dict(v) for c, v in distribution.items()},
        "class_misconceptions": sorted(
            [{"code": k, "label": pack.misconceptions[k].label, "students": sorted(v["students"]),
              "occurrences": v["occurrences"]} for k, v in miscs.items()], key=lambda x: x["code"]),
        "decisions": decisions,
        "alerts": alerts,
    }
