"""Persistance du rejeu : traces en base -> analyses, preuves, diagnostics, profils, recommandations.

Les données dérivées sont toujours RECALCULÉES à partir des traces (immuables) et du référentiel
en base. `recompute_student` efface les données dérivées d'un élève pour un cours puis rejoue
`StudentTimeline` (app/core/timeline.py) séance par séance.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.core.timeline import StudentTimeline, TraceInput
from app.domain_engines import Response
from app.i18n.detect import chapter_language
from app.i18n.messages import ui_language
from app.packs.loader import pack_from_db
from app.packs.schema import Pack


def hint_usage(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> dict[tuple, tuple[int, int]]:
    """Indices reçus par essai : (attempt_id, activité) -> (niveau le plus précis, nombre d'indices)."""
    out: dict[tuple, tuple[int, int]] = {}
    for h in db.scalars(select(m.HintRequest).where(m.HintRequest.student_id == student_id,
                                                    m.HintRequest.course_id == course_id)):
        key = (str(h.attempt_id), h.activity_id)
        lvl, n = out.get(key, (0, 0))
        out[key] = (max(lvl, h.level), n + 1)
    return out


def event_to_trace(ev: m.LearningEvent, act_code: str, session_code: str, via: str | None,
                   hints: dict[tuple, tuple[int, int]] | None = None) -> TraceInput:
    nl = None
    if ev.number_line_bound is not None:
        nl = {"bound": ev.number_line_bound, "closed": ev.number_line_closed, "side": ev.number_line_side}
    resp = Response(steps=list(ev.steps or []), final_answer=ev.final_answer, number_line=nl,
                    context_answer=ev.context_answer, boolean=ev.boolean_answer, fields=ev.form_answer,
                    figure=ev.figure_answer)
    attempt = (ev.client_meta or {}).get("attempt_id")
    level, count = (hints or {}).get((str(attempt), ev.activity_id), (0, 0)) if attempt else (0, 0)
    return TraceInput(id=str(ev.id), session=session_code, activity=act_code, response=resp,
                      occurred_at=ev.occurred_at, via_intervention=via, hint_level=level, hint_count=count)


def _clear_derived(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> None:
    ev_ids = select(m.LearningEvent.id).where(m.LearningEvent.student_id == student_id,
                                              m.LearningEvent.course_id == course_id)
    diag_ids = select(m.Diagnostic.id).where(m.Diagnostic.student_id == student_id,
                                             m.Diagnostic.course_id == course_id)
    prof_ids = select(m.StudentProfile.id).where(m.StudentProfile.student_id == student_id,
                                                 m.StudentProfile.course_id == course_id)
    db.execute(delete(m.DiagnosticEvidence).where(m.DiagnosticEvidence.diagnostic_id.in_(diag_ids)))
    db.execute(delete(m.DiagnosticTransition).where(m.DiagnosticTransition.diagnostic_id.in_(diag_ids)))
    db.execute(delete(m.Evidence).where(m.Evidence.event_id.in_(ev_ids)))
    db.execute(delete(m.ResponseAnalysis).where(m.ResponseAnalysis.event_id.in_(ev_ids)))
    # Les recommandations sont dérivées ; le lien trace -> recommandation est recalculé ci-dessous.
    db.execute(m.LearningEvent.__table__.update().where(m.LearningEvent.id.in_(ev_ids)).values(recommendation_id=None))
    db.execute(delete(m.Recommendation).where(m.Recommendation.diagnostic_id.in_(diag_ids)))
    db.execute(delete(m.Diagnostic).where(m.Diagnostic.id.in_(diag_ids)))
    db.execute(delete(m.CompetencyMasteryHistory).where(m.CompetencyMasteryHistory.profile_id.in_(prof_ids)))
    db.execute(delete(m.CompetencyMastery).where(m.CompetencyMastery.profile_id.in_(prof_ids)))
    db.execute(delete(m.StudentProfile).where(m.StudentProfile.id.in_(prof_ids)))
    db.flush()


def recompute_student(db: Session, student_id: uuid.UUID, course_id: uuid.UUID, pack: Pack | None = None) -> \
        StudentTimeline:
    """Les textes enregistrés (justifications du tuteur, explications de maîtrise) sont écrits dans la langue du
    chapitre (celle du cours de l'enseignant), quelle que soit la personne dont l'action a déclenché le recalcul."""
    if pack is None:
        course_pack = db.scalar(select(m.CoursePack).where(m.CoursePack.course_id == course_id))
        pack = pack_from_db(db, db.get(m.ChapterPack, course_pack.pack_id).code)
    with ui_language(chapter_language(pack)):
        return _recompute_student(db, student_id, course_id, pack)


def _recompute_student(db: Session, student_id: uuid.UUID, course_id: uuid.UUID, pack: Pack | None = None) -> \
        StudentTimeline:
    course_pack = db.scalar(select(m.CoursePack).where(m.CoursePack.course_id == course_id))
    pack_row = db.get(m.ChapterPack, course_pack.pack_id)
    pack = pack or pack_from_db(db, pack_row.code)
    _clear_derived(db, student_id, course_id)

    ids = _IdMaps(db, pack_row.id)
    sessions = list(db.scalars(select(m.LearningSession).where(m.LearningSession.course_id == course_id)
                               .order_by(m.LearningSession.date, m.LearningSession.code)))
    events = list(db.scalars(select(m.LearningEvent).where(m.LearningEvent.student_id == student_id,
                                                           m.LearningEvent.course_id == course_id)
                             .order_by(m.LearningEvent.occurred_at)))
    policy_version = pack.policy.version
    profile = m.StudentProfile(student_id=student_id, course_id=course_id, pack_id=pack_row.id,
                               policy_version=policy_version, computed_at=datetime.now(UTC))
    db.add(profile)
    db.flush()

    tl = StudentTimeline(pack)
    hints = hint_usage(db, student_id, course_id)
    diag_rows: dict[int, m.Diagnostic] = {}
    recos: list[m.Recommendation] = []
    ev_by_id = {str(e.id): e for e in events}
    seq = 0
    last_snapshot = None
    for sess in sessions:
        for ev in (e for e in events if e.session_id == sess.id):
            act_code = ids.activity_code[ev.activity_id]
            reco = _match_recommendation(recos, ev, ids)
            via = (ev.client_meta or {}).get("via_intervention")
            if via is None and reco is not None and reco.intervention_id:
                via = ids.intervention_code.get(reco.intervention_id)
            if reco:
                ev.recommendation_id = reco.id
                reco.status = "presented"
            p = tl.process(event_to_trace(ev, act_code, sess.code, via, hints))
            a = p.analysis
            ana = m.ResponseAnalysis(
                event_id=ev.id, engine=tl.engine.id, engine_version=tl.engine.version, correct=a.correct,
                core_correct=a.core_correct, with_steps=a.with_steps, rupture_line=a.rupture_line,
                misconception_id=ids.misconception_id.get(a.misconception), detector_type=a.detector,
                line_results=a.line_results or None,
                details={"line_solutions": a.line_solutions, "expected_solution": a.expected_solution,
                         "student_solution": a.student_solution, "message": a.message,
                         "unreadable_line": a.unreadable_line, "figure": a.figure})
            db.add(ana)
            db.flush()
            for e in p.evidence:
                seq += 1
                db.add(m.Evidence(student_id=student_id, event_id=ev.id, analysis_id=ana.id,
                                  competency_id=ids.competency_id[e.competency], polarity=e.polarity,
                                  weight=e.weight, kind=e.kind, misconception_id=ids.misconception_id.get(
                                      e.misconception), policy_version=policy_version, provenance_type="rule",
                                  sequence=seq, created_at=ev.occurred_at, hint_level=e.hint_level))
            _sync_diagnostics(db, tl, diag_rows, student_id, course_id, ids, sessions, ev_by_id)
            if reco and reco.action == "discriminating_activity":
                reco.status, reco.completed_at = "completed", ev.occurred_at
                reco.outcome = "hypothèse confirmée" if a.misconception else "réussie : hypothèse non confirmée"
            # Le tuteur réévalue la situation après chaque trace.
            _sync_recommendations(db, tl, recos, diag_rows, student_id, sess.id, ids, ev.occurred_at)
        snap = tl.close_session(sess.code)
        last_snapshot = snap
        for c, res in snap.mastery.items():
            db.add(m.CompetencyMasteryHistory(profile_id=profile.id, competency_id=ids.competency_id[c],
                                              session_id=sess.id, state=res.state,
                                              positive_weight=res.positive_weight,
                                              evidence_count=res.evidence_count, explanation=res.explanation))

    if last_snapshot is None:
        last_snapshot = tl.close_session("-")
    last_at = {}
    for c, evs in tl.evidence.items():
        if evs:
            last_at[c] = ev_by_id[evs[-1].event].occurred_at if evs[-1].event in ev_by_id else None
    for c, res in last_snapshot.mastery.items():
        db.add(m.CompetencyMastery(profile_id=profile.id, competency_id=ids.competency_id[c], state=res.state,
                                   positive_weight=res.positive_weight, evidence_count=res.evidence_count,
                                   last_evidence_at=last_at.get(c), explanation=res.explanation))
    db.flush()
    return tl


def _match_recommendation(open_recos: list[m.Recommendation], ev: m.LearningEvent, ids: _IdMaps):
    """La trace répond-elle à une recommandation du tuteur ? (activité proposée, ou activité d'une intervention)."""
    for r in reversed(open_recos):
        if r.status not in ("proposed", "presented"):
            continue
        if r.action == "discriminating_activity" and r.activity_id == ev.activity_id:
            return r
        if r.action == "intervention" and ev.activity_id in ids.intervention_activities.get(r.intervention_id, set()):
            return r
    return None


def _key(dec) -> tuple:
    return (dec.misconception, dec.action, dec.intervention, dec.activity)


def _sync_recommendations(db, tl: StudentTimeline, recos: list[m.Recommendation], diag_rows, student_id,
                          session_id, ids, at) -> None:
    from app.core.tutor import recommend

    code_of = {v: k for k, v in ids.misconception_id.items()}

    def key(r):
        return (code_of.get(_diag_mis(db, r)), r.action, ids.intervention_code.get(r.intervention_id),
                ids.activity_code.get(r.activity_id))

    # 1. Interventions en cours : terminées quand leur vérification a réussi.
    for r in recos:
        if r.status == "presented" and r.action == "intervention":
            d = db.get(m.Diagnostic, r.diagnostic_id)
            if d.status in ("resolving", "resolved"):
                r.status, r.outcome, r.completed_at = "completed", "vérification réussie", at
    in_progress = {key(r)[0] for r in recos if r.status == "presented" and r.action == "intervention"}
    # 2. Décisions de la politique du tuteur (sauf pour une erreur dont l'intervention est en cours).
    decisions = recommend(tl.pack, tl.diags, tl.tried, tl.done_activities)
    wanted = {_key(d): d for d in decisions if d.misconception not in in_progress}
    for r in recos:
        k = key(r)
        if r.status == "proposed" and k not in wanted:
            r.status, r.outcome = "dismissed", "n'est plus d'actualité"
        if r.status in ("proposed", "presented"):
            wanted.pop(k, None)
    for dec in wanted.values():
        diag = next(row for st, row in diag_rows.values() if st is tl.diags[dec.misconception])
        r = m.Recommendation(
            student_id=student_id, diagnostic_id=diag.id, session_id=session_id, action=dec.action,
            intervention_id=ids.intervention_id.get(dec.intervention), activity_id=ids.activity_id.get(dec.activity),
            policy_rule=dec.rule, rationale=dec.rationale, status="proposed", decided_by="rule", created_at=at)
        db.add(r)
        db.flush()
        recos.append(r)


def _diag_mis(db, r: m.Recommendation):
    d = db.get(m.Diagnostic, r.diagnostic_id)
    return d.misconception_id if d else None


def _sync_diagnostics(db, tl: StudentTimeline, rows: dict[int, tuple], student_id, course_id, ids,
                      sessions, ev_by_id) -> None:
    """Reporte en base l'état des diagnostics du rejeu. `rows` : id(DiagnosticState) -> (état, ligne)."""
    sess_id = {s.code: s.id for s in sessions}
    for code, d in tl.diags.items():
        entry = rows.get(id(d))
        if entry is None:
            first_event = ev_by_id.get(d.occurrences[0])
            row = m.Diagnostic(student_id=student_id, course_id=course_id, misconception_id=ids.misconception_id[code],
                               status=d.status, confidence=d.confidence, provenance_type="rule",
                               opened_in_session=sess_id.get(d.opened_in),
                               opened_at=first_event.occurred_at if first_event else datetime.now(UTC))
            db.add(row)
            db.flush()
            entry = rows[id(d)] = (d, row)
            row.synced = [0, 0, 0]  # type: ignore[attr-defined]
        row = entry[1]
        row.status, row.confidence = d.status, d.confidence
        row.resolving_since = sess_id.get(d.resolving_since) if d.resolving_since else None
        if d.status in ("rejected", "resolved") and row.closed_at is None:
            last = ev_by_id.get(d.transitions[-1].event)
            row.closed_at = last.occurred_at if last else datetime.now(UTC)
        n_tr, n_sup, n_con = row.synced
        for t in d.transitions[n_tr:]:
            ev = ev_by_id.get(t.event)
            db.add(m.DiagnosticTransition(diagnostic_id=row.id, from_status=t.from_status, to_status=t.to_status,
                                          rule_id=t.rule, event_id=ev.id if ev else None,
                                          session_id=sess_id.get(t.session),
                                          at=ev.occurred_at if ev else datetime.now(UTC)))
        for e in d.supporting[n_sup:]:
            if e in ev_by_id:
                db.add(m.DiagnosticEvidence(diagnostic_id=row.id, event_id=ev_by_id[e].id, stance="supports"))
        for e in d.contradicting[n_con:]:
            if e in ev_by_id:
                db.add(m.DiagnosticEvidence(diagnostic_id=row.id, event_id=ev_by_id[e].id, stance="contradicts"))
        row.synced = [len(d.transitions), len(d.supporting), len(d.contradicting)]
    db.flush()


class _IdMaps:
    def __init__(self, db: Session, pack_id: uuid.UUID):
        def cmap(model):
            return {r.code: r.id for r in db.scalars(select(model).where(model.pack_id == pack_id))}

        self.competency_id = cmap(m.Competency)
        self.misconception_id = cmap(m.Misconception)
        self.intervention_id = cmap(m.Intervention)
        self.activity_id = cmap(m.Activity)
        self.activity_code = {v: k for k, v in self.activity_id.items()}
        self.intervention_code = {v: k for k, v in self.intervention_id.items()}
        self.intervention_activities: dict[uuid.UUID, set[uuid.UUID]] = {}
        for ia in db.scalars(select(m.InterventionActivity)):
            self.intervention_activities.setdefault(ia.intervention_id, set()).add(ia.activity_id)
