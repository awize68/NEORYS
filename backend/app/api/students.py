"""Module 4 — Profils des élèves (et saisie d'une nouvelle réponse : module 5, tuteur)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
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
)
from app.auth.deps import can_access_student, current_user
from app.config import get_settings
from app.core.hints import LEVEL_LABEL
from app.db import get_db
from app.i18n.messages import tr
from app.llm.provider import LlmService, get_provider
from app.services import xapi
from app.services.capsules import offers as capsule_offers
from app.services.pipeline import recompute_student
from app.services.student_view import chapter_summary, course_packs, student_courses, student_progress

router = APIRouter(prefix="/api/students", tags=["élèves"])


def _resolve(db: Session, user: m.User, student_id: str, course_code: str | None) -> tuple[m.User, m.Course]:
    sid = user.id if student_id == "me" else uuid.UUID(student_id)
    student = db.get(m.User, sid)
    if student is None or student.role != "student":
        raise HTTPException(404, "Élève inconnu")
    if course_code:
        course = get_course(db, course_code)
    else:
        # Cours par défaut : le premier qui a un chapitre NEORYS (les autres matières n'ont pas d'exercices).
        has_pack = select(m.CoursePack.course_id).where(m.CoursePack.course_id == m.Course.id).exists()
        course = db.scalar(select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id)
                           .where(m.GroupMember.user_id == student.id)
                           .order_by(has_pack.desc(), m.Course.code).limit(1))
        if course is None:
            raise HTTPException(404, "Aucun cours pour cet élève")
    if not can_access_student(db, user, student, course):
        raise HTTPException(403, "Accès refusé à ce profil")
    return student, course


def _hint_out(h: m.HintRequest, codes, sess_code: dict) -> dict[str, Any]:
    return {"id": str(h.id), "attempt": str(h.attempt_id), "activity": codes["activity"].get(h.activity_id),
            "session": sess_code.get(h.session_id), "at": h.occurred_at, "level": h.level,
            "level_label": LEVEL_LABEL.get(h.level, str(h.level)), "situation": h.situation,
            "misconception": codes["misconception"].get(h.misconception_id),
            "competency": codes["competency"].get(h.competency_id), "line": h.line, "text": h.text,
            "rephrased": h.rephrased_text is not None, "steps": h.steps or [],
            "reason": (h.details or {}).get("reason"), "twin": (h.details or {}).get("twin")}


def _event_out(ev: m.LearningEvent, a: m.ResponseAnalysis | None, evidence: list[m.Evidence], codes, pack,
               session_code: str | None, hints: list[dict] | None = None, student_view: bool = False) -> dict[str, Any]:
    """`student_view` : vue de l'élève lui-même. Ni solution attendue, ni ensemble de solutions de chaque ligne
    (la première ligne recopie l'énoncé : son ensemble de solutions EST la réponse), ni code d'erreur type."""
    act_code = codes["activity"][ev.activity_id]
    act = pack.activity_or_item(act_code)
    mc = codes["misconception"].get(a.misconception_id) if a and a.misconception_id else None
    out = {
        "id": str(ev.id), "code": ev.code, "session": session_code, "occurred_at": ev.occurred_at,
        "activity": {"code": act_code, "title": act.title, "statement": act.statement, "role": act.role,
                     "type": act.type},
        "input_mode": ev.input_mode, "steps": ev.steps, "final_answer": ev.final_answer,
        "number_line": None if ev.number_line_bound is None else {
            "bound": ev.number_line_bound, "closed": ev.number_line_closed, "side": ev.number_line_side},
        "context_answer": ev.context_answer, "boolean_answer": ev.boolean_answer, "form_answer": ev.form_answer,
        "figure_answer": ev.figure_answer,
        "via_recommendation": str(ev.recommendation_id) if ev.recommendation_id else None,
        "analysis": None if a is None else {
            "correct": a.correct, "core_correct": a.core_correct, "with_steps": a.with_steps,
            "rupture_line": a.rupture_line, "line_results": a.line_results, "misconception": mc,
            "misconception_label": pack.misconceptions[mc].label if mc else None, "detector": a.detector_type,
            "engine": f"{a.engine}@{a.engine_version}", **(a.details or {})},
        "evidence": [{"competency": codes["competency"][e.competency_id], "polarity": e.polarity, "weight": e.weight,
                      "kind": e.kind, "hint_level": e.hint_level} for e in evidence],
        "hints": hints or [],
        "hint_level": max((h["level"] for h in hints or []), default=0),
    }
    if student_view and out["analysis"]:
        for k in ("expected_solution", "line_solutions"):
            out["analysis"].pop(k, None)
        out["analysis"] |= {"misconception": None, "misconception_label": None, "detector": None}
    return out


def _student_and_courses(db: Session, user: m.User, student_id: str) -> tuple[m.User, list[m.Course]]:
    sid = user.id if student_id == "me" else uuid.UUID(student_id)
    student = db.get(m.User, sid)
    if student is None or student.role != "student":
        raise HTTPException(404, "Élève inconnu")
    courses = [c for c in student_courses(db, student) if can_access_student(db, user, student, c)]
    if not courses:
        raise HTTPException(403, "Accès refusé à ce profil")
    return student, courses


@router.get("/{student_id}/progress")
def progress(student_id: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """« Mon parcours » : état de chaque compétence, chapitre par chapitre, formulé pour l'élève."""
    student, courses = _student_and_courses(db, user, student_id)
    return {"student": {"name": student.pseudonym or student.display_name},
            "chapters": student_progress(db, student, courses, published_only=user.role == "student")}


@router.get("/{student_id}/chapters/{pack_code}/summary")
def summary(student_id: str, pack_code: str, course: str | None = Query(None),
            session: str | None = Query(None, description="Séance (par défaut la dernière)"),
            db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Résumé de cours du chapitre : l'essentiel, les méthodes, les astuces utiles à cet élève, et des
    exemples résolus revérifiés par le moteur de domaine."""
    student, courses = _student_and_courses(db, user, student_id)
    for crs in courses:
        if course and crs.code != course:
            continue
        for pack_row in course_packs(db, crs, published_only=user.role == "student"):
            if pack_row.code == pack_code:
                return chapter_summary(db, student, crs, pack_row, session)
    raise HTTPException(404, "Chapitre inconnu pour cet élève")


@router.get("/{student_id}")
def student_profile(student_id: str, course: str | None = Query(None), session: str | None = Query(None),
                    db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    student, crs = _resolve(db, user, student_id, course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    codes = code_maps(db, pack_row)
    sessions = sessions_of(db, crs)
    current, upto = pick_session(sessions, session)
    sess_code = {s.id: s.code for s in sessions}
    prof = profile_of(db, student, crs)

    history: dict[str, list[dict]] = {c: [] for c in pack.competencies}
    mastery: dict[str, dict] = {c: {"state": "not_observed", "positive_weight": 0, "evidence_count": 0,
                                    "explanation": tr("mastery.none")} for c in pack.competencies}
    if prof:
        for h in db.scalars(select(m.CompetencyMasteryHistory).where(m.CompetencyMasteryHistory.profile_id == prof.id)):
            c = codes["competency"][h.competency_id]
            row = {"session": sess_code.get(h.session_id), "state": h.state, "positive_weight": h.positive_weight,
                   "evidence_count": h.evidence_count, "explanation": h.explanation}
            history[c].append(row)
            if current and h.session_id == current.id:
                mastery[c] = row
        order = {s.code: i for i, s in enumerate(sessions)}
        for c in history:
            history[c].sort(key=lambda r: order.get(r["session"], 99))

    events = list(db.scalars(select(m.LearningEvent).where(m.LearningEvent.student_id == student.id,
                                                           m.LearningEvent.course_id == crs.id,
                                                           m.LearningEvent.session_id.in_(upto))
                             .order_by(m.LearningEvent.occurred_at)))
    ev_ids = [e.id for e in events]
    analyses = {a.event_id: a for a in db.scalars(select(m.ResponseAnalysis).where(
        m.ResponseAnalysis.event_id.in_(ev_ids)).order_by(m.ResponseAnalysis.analyzed_at))}
    evid: dict[uuid.UUID, list[m.Evidence]] = {}
    for e in db.scalars(select(m.Evidence).where(m.Evidence.event_id.in_(ev_ids)).order_by(m.Evidence.sequence)):
        evid.setdefault(e.event_id, []).append(e)
    ev_code = {e.id: e.code or str(e.id) for e in events}
    hint_rows = list(db.scalars(select(m.HintRequest).where(m.HintRequest.student_id == student.id,
                                                            m.HintRequest.course_id == crs.id)
                                .order_by(m.HintRequest.occurred_at)))
    hint_rows = [h for h in hint_rows if h.session_id is None or h.session_id in upto]
    hints_by_attempt: dict[str, list[dict]] = {}
    for h in hint_rows:
        hints_by_attempt.setdefault(str(h.attempt_id), []).append(_hint_out(h, codes, sess_code))
    submitted = {str((e.client_meta or {}).get("attempt_id")) for e in events}

    diags = []
    for d in db.scalars(select(m.Diagnostic).where(m.Diagnostic.student_id == student.id,
                                                   m.Diagnostic.course_id == crs.id).order_by(m.Diagnostic.opened_at)):
        status = diagnostic_status_at(db, d, upto)
        if status is None:
            continue
        mc = codes["misconception"].get(d.misconception_id)
        mis = pack.misconceptions.get(mc) if mc else None
        trs = [t for t in db.scalars(select(m.DiagnosticTransition).where(
            m.DiagnosticTransition.diagnostic_id == d.id).order_by(m.DiagnosticTransition.at)) if t.session_id in upto]
        links = list(db.scalars(select(m.DiagnosticEvidence).where(m.DiagnosticEvidence.diagnostic_id == d.id)))
        diags.append({
            "id": str(d.id), "misconception": mc, "label": mis.label if mis else d.free_label,
            "description": mis.description if mis else None, "likely_cause": mis.likely_cause if mis else None,
            "competencies": mis.competencies if mis else [], "status": status, "confidence": d.confidence,
            "provenance": d.provenance_type, "opened_in": sess_code.get(d.opened_in_session),
            "transitions": [{"from": t.from_status, "to": t.to_status, "session": sess_code.get(t.session_id),
                             "event": ev_code.get(t.event_id), "rule": t.rule_id, "at": t.at} for t in trs],
            "supports": [ev_code[x.event_id] for x in links if x.stance == "supports" and x.event_id in ev_code],
            "contradicts": [ev_code[x.event_id] for x in links if x.stance == "contradicts" and x.event_id in ev_code],
        })

    recos = []
    for r in db.scalars(select(m.Recommendation).where(m.Recommendation.student_id == student.id,
                                                       m.Recommendation.session_id.in_(upto))
                        .order_by(m.Recommendation.created_at)):
        ic, ac = codes["intervention"].get(r.intervention_id), codes["activity"].get(r.activity_id)
        d = db.get(m.Diagnostic, r.diagnostic_id)
        recos.append({"id": str(r.id), "action": r.action, "misconception": codes["misconception"].get(
            d.misconception_id) if d else None, "intervention": ic,
            "intervention_label": pack.interventions[ic].label if ic else None,
            "activity": ac, "activity_statement": pack.activity_or_item(ac).statement if ac else None,
            "rationale": r.rationale, "rule": r.policy_rule, "status": r.status, "outcome": r.outcome,
            "session": sess_code.get(r.session_id)})

    return {
        "student": {"id": str(student.id), "code": student.code, "name": student.display_name,
                    "pseudonym": student.pseudonym},
        "course": {"code": crs.code, "label": crs.label},
        "sessions": [{"code": s.code, "label": s.label, "date": s.date} for s in sessions],
        "session": current.code if current else None,
        "competencies": [{"code": c.id, "label": c.label} for c in pack.competencies.values()],
        "mastery": mastery,
        "history": history,
        # L'élève ne voit pas les hypothèses de diagnostic brutes (cahier des charges §2, rôle élève).
        "diagnostics": diags if user.role != "student" else [],
        "recommendations": recos if user.role != "student" else [],
        "events": [_event_out(e, analyses.get(e.id), evid.get(e.id, []), codes, pack, sess_code.get(e.session_id),
                              hints_by_attempt.get(str((e.client_meta or {}).get("attempt_id"))),
                              student_view=user.role == "student")
                   for e in events],
        "hints": {
            "total": sum(1 for h in hint_rows if h.level < 5),
            "by_level": {lvl: sum(1 for h in hint_rows if h.level == lvl) for lvl in (1, 2, 3, 4, 5)},
            "solutions_shown": sum(1 for h in hint_rows if h.level == 5),
            "by_focus": _hints_by_focus([h for h in hint_rows if h.level < 5], codes, pack),
            "unsubmitted": [h for a, hs in hints_by_attempt.items() if a not in submitted for h in hs],
            "policy": {"positive_factor": pack.policy.hints.positive_factor,
                       "not_strong_from_level": pack.policy.hints.not_strong_from_level},
        },
    }


def _hints_by_focus(rows: list[m.HintRequest], codes, pack) -> list[dict[str, Any]]:
    """Indices demandés, regroupés par erreur type ou par compétence : où l'élève a besoin d'aide."""
    groups: dict[str, dict[str, Any]] = {}
    for h in rows:
        mc, cc = codes["misconception"].get(h.misconception_id), codes["competency"].get(h.competency_id)
        key = mc or cc or h.focus
        label = (pack.misconceptions[mc].label if mc in pack.misconceptions else
                 pack.competencies[cc].label if cc in pack.competencies else key)
        g = groups.setdefault(key, {"code": key, "kind": "misconception" if mc else "competency", "label": label,
                                    "count": 0, "max_level": 0, "attempts": set()})
        g["count"] += 1
        g["max_level"] = max(g["max_level"], h.level)
        g["attempts"].add(str(h.attempt_id))
    out = [{**g, "attempts": len(g["attempts"])} for g in groups.values()]
    return sorted(out, key=lambda g: (-g["count"], g["code"]))


@router.get("/{student_id}/competencies/{competency}/evidence")
def competency_evidence(student_id: str, competency: str, course: str | None = Query(None),
                        session: str | None = Query(None), db: Session = Depends(get_db),
                        user: m.User = Depends(current_user)):
    """« Pourquoi cet état ? » : les preuves, dans l'ordre, et la règle appliquée."""
    student, crs = _resolve(db, user, student_id, course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    if competency not in pack.competencies:
        raise HTTPException(404, "Compétence inconnue")
    codes = code_maps(db, pack_row)
    comp_id = next(k for k, v in codes["competency"].items() if v == competency)
    sessions = sessions_of(db, crs)
    current, upto = pick_session(sessions, session)
    sess_code = {s.id: s.code for s in sessions}
    rows = db.execute(select(m.Evidence, m.LearningEvent)
                      .join(m.LearningEvent, m.LearningEvent.id == m.Evidence.event_id)
                      .where(m.Evidence.student_id == student.id, m.Evidence.competency_id == comp_id,
                             m.LearningEvent.session_id.in_(upto)).order_by(m.Evidence.sequence)).all()
    prof = profile_of(db, student, crs)
    hist = None
    if prof and current:
        hist = db.scalar(select(m.CompetencyMasteryHistory).where(
            m.CompetencyMasteryHistory.profile_id == prof.id, m.CompetencyMasteryHistory.competency_id == comp_id,
            m.CompetencyMasteryHistory.session_id == current.id))
    window = pack.policy.window
    return {
        "competency": {"code": competency, "label": pack.competencies[competency].label},
        "state": hist.state if hist else "not_observed",
        "explanation": hist.explanation if hist else tr("mastery.none"),
        "policy": {"version": pack.policy.version, "window": window, "weights": pack.policy.evidence_weights,
                   "rules": pack.policy.states},
        "evidence": [{"event": ev.code, "session": sess_code.get(ev.session_id),
                      "activity": codes["activity"][ev.activity_id], "kind": e.kind, "polarity": e.polarity,
                      "weight": e.weight,
                      "misconception": (None if user.role == "student"
                                        else codes["misconception"].get(e.misconception_id)),
                      "hint_level": e.hint_level,
                      "in_window": i >= len(rows) - window, "at": ev.occurred_at}
                     for i, (e, ev) in enumerate(rows)],
    }


def _capsule_for(db: Session, crs: m.Course, capsule_id: uuid.UUID) -> m.Capsule:
    cap = db.get(m.Capsule, capsule_id)
    if cap is None or cap.pack_id != course_pack_row(db, crs).id or cap.status != "validated":
        raise HTTPException(404, "Capsule inconnue ou pas encore validée par le professeur")
    return cap


@router.get("/me/capsules")
def my_capsules(course: str | None = Query(None), db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    """Capsules déjà faites dans un cours, à revoir depuis le dossier « Cours » (docs/28)."""
    from app.services.capsules import my_capsules as mine

    student, crs = _resolve(db, user, "me", course)
    return {"course": crs.code, "capsules": mine(db, student, crs)}


@router.get("/me/capsules/after-test/{record_id}")
def capsule_after_test(record_id: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Capsule proposée pendant le parcours après un contrôle (docs/28), ou `null`."""
    from app.services import moodle
    from app.services.capsules import after_test_offer

    if user.role != "student":
        raise HTTPException(403, "Réservé à l'élève")
    try:
        return {"capsule": after_test_offer(db, user, record_id)}
    except moodle.MoodleError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/{student_id}/capsules/{capsule_id}")
def capsule(student_id: str, capsule_id: uuid.UUID, course: str | None = Query(None), db: Session = Depends(get_db),
            user: m.User = Depends(current_user)):
    """Brique d'une capsule validée, pour le lecteur (frontend/public/capsules/lecteur.html)."""
    student, crs = _resolve(db, user, student_id, course)
    cap = _capsule_for(db, crs, capsule_id)
    done = db.scalars(select(m.CapsuleResult.decision).where(m.CapsuleResult.capsule_id == cap.id,
                                                             m.CapsuleResult.student_id == student.id)).all()
    return {"id": str(cap.id), "title": cap.title, "brique": cap.brique, "passages": len(done)}


class CapsuleResultIn(BaseModel):
    payload: dict[str, Any] = Field(description="Message `capsule:resultat` envoyé par le lecteur")


@router.post("/{student_id}/capsules/{capsule_id}/results", status_code=201)
def capsule_result(student_id: str, capsule_id: uuid.UUID, body: CapsuleResultIn, course: str | None = Query(None),
                   db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Fin de capsule : le résultat est gardé tel quel (immuable) ; le recommandeur en tient compte."""
    from app.services.capsules import record_result

    student, crs = _resolve(db, user, student_id, course)
    if user.id != student.id:
        raise HTTPException(403, "Seul l'élève enregistre le résultat de sa capsule")
    cap = _capsule_for(db, crs, capsule_id)
    try:
        row = record_result(db, cap, student, crs, body.payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.add(m.AuditLog(actor=f"user:{user.username}", action="capsule_result.create", object_type="capsule_result",
                      object_id=row.id, details={"capsule": cap.code, "decision": row.decision}))
    db.commit()
    return {"id": str(row.id), "decision": row.decision, "next_review": row.next_review,
            "help_requested": row.help_requested}


class AttemptIn(BaseModel):
    activity: str = Field(description="Code de l'activité (E10, V01...)")
    steps: list[str] | None = None
    final_answer: str | None = None
    number_line: dict[str, Any] | None = None
    context_answer: int | None = None
    boolean: bool | None = None
    fields: dict[str, str] | None = None
    figure: dict[str, Any] | None = Field(None, description="Figure construite (exercice de construction)")
    session: str | None = Field(None, description="Séance (par défaut la dernière)")
    attempt_id: uuid.UUID | None = Field(None, description="Essai auquel se rattachent les indices demandés")


@router.post("/{student_id}/attempts", status_code=201)
def submit_attempt(student_id: str, body: AttemptIn, course: str | None = Query(None), db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    """Enregistre une nouvelle trace (immuable), puis recalcule preuves, diagnostics, maîtrise et tuteur."""
    student, crs = _resolve(db, user, student_id, course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)
    try:
        act = pack.activity_or_item(body.activity)
    except KeyError as exc:
        raise HTTPException(404, f"Activité inconnue : {body.activity}") from exc
    act_row = db.scalar(select(m.Activity).where(m.Activity.pack_id == pack_row.id, m.Activity.code == act.id))
    sessions = sessions_of(db, crs)
    sess, _ = pick_session(sessions, body.session)
    if sess is None:
        raise HTTPException(409, "Aucune séance ouverte pour ce cours")
    nl = body.number_line or {}
    mode = "figure" if body.figure else "form" if body.fields else "steps" if body.steps else "final"
    last = db.scalar(select(m.LearningEvent.occurred_at).where(m.LearningEvent.student_id == student.id)
                     .order_by(m.LearningEvent.occurred_at.desc()).limit(1))
    now = datetime.now(UTC)
    ev = m.LearningEvent(
        student_id=student.id, course_id=crs.id, session_id=sess.id, activity_id=act_row.id,
        occurred_at=max(now, last + timedelta(minutes=1)) if last else now, input_mode=mode, steps=body.steps,
        final_answer=body.final_answer, number_line_bound=None if not nl else str(nl.get("bound")),
        number_line_closed=nl.get("closed"), number_line_side=nl.get("side"), context_answer=body.context_answer,
        boolean_answer=body.boolean, form_answer=body.fields, figure_answer=body.figure,
        client_meta={"source": "api", "submitted_by": str(user.id)}
        | ({"attempt_id": str(body.attempt_id)} if body.attempt_id else {}))
    db.add(ev)
    db.flush()
    recompute_student(db, student.id, crs.id, pack)
    xapi.record_event(db, ev)
    db.add(m.AuditLog(actor=f"user:{user.username}", action="learning_event.create", object_type="learning_event",
                      object_id=ev.id, details={"activity": act.id}))
    db.commit()
    return student_profile(str(student.id), crs.code, None, db, user) | {"created_event": str(ev.id)}


@router.get("/{student_id}/recommendations/{reco_id}/explanation")
def recommendation_explanation(student_id: str, reco_id: str, course: str | None = Query(None),
                               db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Explication pour l'élève d'une intervention recommandée, via l'interface LLM (hors ligne par défaut)."""
    student, crs = _resolve(db, user, student_id, course)
    r = db.get(m.Recommendation, uuid.UUID(reco_id))
    if r is None or r.student_id != student.id or r.intervention_id is None:
        raise HTTPException(404, "Recommandation d'intervention inconnue")
    itv = db.get(m.Intervention, r.intervention_id)
    d = db.get(m.Diagnostic, r.diagnostic_id)
    mis = db.get(m.Misconception, d.misconception_id) if d and d.misconception_id else None
    svc = LlmService(get_provider(get_settings().llm_provider), db)
    out, call = svc.run("explain_intervention_for_student", {
        "intervention_code": itv.code, "reference_explanation": itv.explanation,
        "misconception_label": mis.label if mis else ""})
    db.commit()
    return {"intervention": itv.code, "label": itv.label, "text": out.text,
            "provenance": {"type": "ai", "provider": call.provider, "model": call.model,
                           "prompt": f"{call.prompt_id}@v{call.prompt_version}", "llm_call": str(call.id),
                           "replayed": call.provider == "offline"}}


@router.get("/{student_id}/next")
def next_activity(student_id: str, course: str | None = Query(None), db: Session = Depends(get_db),
                  user: m.User = Depends(current_user)):
    """Exercice suivant conseillé et « Pourquoi cet exercice ? » (app/core/recommender.py). Calculé à partir du
    profil recalculé ; aucun appel au LLM. L'élève reçoit seulement la justification qui lui est destinée."""
    from app.core.recommender import OpenRemediation, next_step

    student, crs = _resolve(db, user, student_id, course)
    pack_row = course_pack_row(db, crs)
    pack = load_pack_cached(db, pack_row)

    def code(model, oid):
        return db.scalar(select(model.code).where(model.id == oid)) if oid else None

    prof = db.scalar(select(m.StudentProfile).where(m.StudentProfile.student_id == student.id,
                                                    m.StudentProfile.course_id == crs.id))
    mastery = {} if prof is None else {
        code(m.Competency, cm.competency_id): cm.state
        for cm in db.scalars(select(m.CompetencyMastery).where(m.CompetencyMastery.profile_id == prof.id))}
    done = {code(m.Activity, a) for a in db.scalars(select(m.LearningEvent.activity_id).where(
        m.LearningEvent.student_id == student.id, m.LearningEvent.course_id == crs.id))}
    recos = []
    for r in db.scalars(select(m.Recommendation).where(m.Recommendation.student_id == student.id,
                                                       m.Recommendation.status.in_(("proposed", "presented")))
                        .order_by(m.Recommendation.created_at)):
        diag = db.get(m.Diagnostic, r.diagnostic_id) if r.diagnostic_id else None
        recos.append(OpenRemediation(r.action, code(m.Misconception, diag.misconception_id) if diag else None,
                                     code(m.Activity, r.activity_id), code(m.Intervention, r.intervention_id),
                                     r.rationale or "", started=r.status == "presented"))
    setbacks, prereq_results = _recent_setbacks_and_prerequisites(db, pack, pack_row, student.id, crs.id)
    offers, capsule_today = capsule_offers(db, pack_row, student.id, crs.id)
    step = next_step(pack, mastery, done, recos, setbacks=setbacks, prereq_results=prereq_results,
                     capsules=offers, capsule_today=capsule_today)
    act = pack.activities.get(step.activity) if step.activity else None
    out = {"kind": step.kind, "activity": step.activity, "title": act.title if act else step.capsule_title,
           "statement": act.statement if act else None, "why": step.student_message, "capsule": step.capsule,
           "mode": "after_course"}
    if user.role != "student":
        out |= {"competency": step.competency, "misconception": step.misconception, "rule": step.rule,
                "rationale": step.rationale, "alternatives": step.alternatives, "prerequisite": step.prerequisite}
    return out


def _recent_setbacks_and_prerequisites(db: Session, pack, pack_row, student_id, course_id) -> \
        tuple[dict[str, int], dict[str, list[bool]]]:
    """Pour le recommandeur : erreurs parmi les dernières preuves de chaque compétence (fenêtre de la politique
    de maîtrise), et résultats des rappels de prérequis dans l'ordre (réussi sans indice décisif ou non), capsules
    de prérequis terminées comprises."""
    from app.services.capsules import prerequisite_results
    from app.services.pipeline import hint_usage

    pack_id = pack_row.id

    comp_code = dict(db.execute(select(m.Competency.id, m.Competency.code)
                                .where(m.Competency.pack_id == pack_id)).all())
    per_comp: dict[str, list[int]] = {}
    for cid, pol in db.execute(select(m.Evidence.competency_id, m.Evidence.polarity)
                               .join(m.LearningEvent, m.LearningEvent.id == m.Evidence.event_id)
                               .where(m.Evidence.student_id == student_id, m.LearningEvent.course_id == course_id)
                               .order_by(m.Evidence.sequence)):
        if cid in comp_code:
            per_comp.setdefault(comp_code[cid], []).append(pol)
    window = pack.policy.window
    setbacks = {c: sum(1 for p in pols[-window:] if p < 0) for c, pols in per_comp.items()}

    prereq_acts = {a.id: a.prerequisite for a in pack.activities.values() if a.prerequisite}
    timed: list[tuple[Any, str, bool]] = prerequisite_results(db, pack_row, student_id, course_id)
    if prereq_acts:
        hints = hint_usage(db, student_id, course_id)
        rows = db.execute(select(m.LearningEvent, m.Activity.code, m.ResponseAnalysis.core_correct)
                          .join(m.Activity, m.Activity.id == m.LearningEvent.activity_id)
                          .join(m.ResponseAnalysis, m.ResponseAnalysis.event_id == m.LearningEvent.id)
                          .where(m.LearningEvent.student_id == student_id, m.LearningEvent.course_id == course_id,
                                 m.Activity.pack_id == pack_id, m.Activity.code.in_(list(prereq_acts)))
                          .order_by(m.LearningEvent.occurred_at))
        for ev, code, ok in rows:
            attempt = (ev.client_meta or {}).get("attempt_id")
            level = hints.get((str(attempt), ev.activity_id), (0, 0))[0] if attempt else 0
            timed.append((ev.occurred_at, prereq_acts[code], bool(ok) and not pack.policy.assisted(level)))
    results: dict[str, list[bool]] = {}
    for _, p, ok in sorted(timed, key=lambda x: x[0]):
        results.setdefault(p, []).append(ok)
    return setbacks, results
