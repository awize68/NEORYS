"""Espace élève : progression par chapitre et résumé de cours.

Tout ce qui est montré à l'élève est formulé pour lui (pas de codes C3 / M07 seuls, pas de poids
de preuves) et ne provient que du référentiel publiable (voir `publishable`). Les exemples résolus
sont revérifiés par le moteur de domaine avant chaque affichage.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import diagnostic_status_at, load_pack_cached, pick_session, sessions_of
from app.domain_engines import get_engine
from app.packs import schema as s

STATE_RANK = {"not_observed": 0, "fragile": 1, "in_progress": 2, "mastered": 3}

STUDENT_STATE = {
    "not_observed": {"label": "Pas encore vue",
                     "message": "On ne l'a pas encore travaillée dans tes exercices : elle viendra bientôt."},
    "fragile": {"label": "À consolider",
                "message": "C'est le moment de t'entraîner : relis la méthode et ses astuces, chaque essai "
                           "t'aide à progresser."},
    "in_progress": {"label": "En bonne voie",
                    "message": "Tu es en bonne voie : encore quelques réussites et ce sera acquis."},
    "mastered": {"label": "Acquise", "message": "Bravo, tu as montré plusieurs fois que tu sais le faire."},
}

TREND_MESSAGE = {
    "up": "Tu as progressé depuis la séance précédente.",
    "down": "Un peu plus difficile cette fois-ci, c'est normal quand on apprend : on s'y remet.",
}

# Difficultés encore actives : celles-ci font remonter les astuces correspondantes.
ACTIVE_DIAGNOSTIC = ("open", "confirmed", "resolving", "escalated")


def publishable(row: Any) -> bool:
    """Un objet du référentiel peut-il être montré à l'élève ?

    Jamais s'il est rejeté ou à réviser. Un objet proposé par l'IA seulement une fois validé par
    l'enseignant. Le contenu saisi par l'enseignant (pack, documents) est publiable dès qu'il est
    dans le référentiel.
    """
    if row.validation_status in ("rejected", "to_review"):
        return False
    if row.provenance_type == "ai":
        return row.validation_status == "validated"
    return True


def student_courses(db: Session, student: m.User) -> list[m.Course]:
    return list(db.scalars(select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id)
                           .where(m.GroupMember.user_id == student.id).order_by(m.Course.code)))


def course_packs(db: Session, course: m.Course, published_only: bool = False) -> list[m.ChapterPack]:
    """Chapitres de l'enseignement dans l'ordre de la progression ; l'élève ne voit que les chapitres publiés."""
    q = select(m.ChapterPack).join(m.CoursePack, m.CoursePack.pack_id == m.ChapterPack.id) \
        .where(m.CoursePack.course_id == course.id)
    if published_only:
        q = q.where(m.CoursePack.status == "published")
    return list(db.scalars(q.order_by(m.CoursePack.position, m.ChapterPack.code)))


def _student_label(c: m.Competency) -> str:
    return c.student_label or c.label


def _trend(states: list[str]) -> str | None:
    """Évolution entre les deux dernières séances où la compétence a un état."""
    if len(states) < 2:
        return None
    a, b = STATE_RANK[states[-2]], STATE_RANK[states[-1]]
    return "up" if b > a else "down" if b < a else "same"


def chapter_progress(db: Session, student: m.User, course: m.Course, pack_row: m.ChapterPack,
                     session: str | None = None) -> dict[str, Any]:
    """État de chaque compétence du chapitre après chaque séance (jusqu'à `session`), formulé pour l'élève."""
    sessions = sessions_of(db, course)
    if session:
        current, _ = pick_session(sessions, session)
        sessions = sessions[: sessions.index(current) + 1]
    comps = [c for c in db.scalars(select(m.Competency).where(m.Competency.pack_id == pack_row.id)
                                   .order_by(m.Competency.code)) if publishable(c)]
    prof = db.scalar(select(m.StudentProfile).where(m.StudentProfile.student_id == student.id,
                                                    m.StudentProfile.course_id == course.id,
                                                    m.StudentProfile.pack_id == pack_row.id))
    by_comp: dict[uuid.UUID, dict[uuid.UUID | None, str]] = {}
    if prof:
        for h in db.scalars(select(m.CompetencyMasteryHistory)
                            .where(m.CompetencyMasteryHistory.profile_id == prof.id)
                            .order_by(m.CompetencyMasteryHistory.at)):
            by_comp.setdefault(h.competency_id, {})[h.session_id] = h.state

    out_comps = []
    for c in comps:
        per_session = by_comp.get(c.id, {})
        history = [{"session": x.code, "state": per_session.get(x.id, "not_observed"),
                    "label": STUDENT_STATE[per_session.get(x.id, "not_observed")]["label"]}
                   for x in sessions if x.id in per_session]
        state = history[-1]["state"] if history else "not_observed"
        trend = _trend([h["state"] for h in history])
        message = STUDENT_STATE[state]["message"]
        if trend in TREND_MESSAGE and not (trend == "up" and state == "mastered"):
            message = f"{message} {TREND_MESSAGE[trend]}" if trend == "down" else f"{TREND_MESSAGE[trend]} {message}"
        first_seen = next((h for h in history if h["state"] != "not_observed"), None)
        out_comps.append({
            "code": c.code, "label": _student_label(c), "teacher_label": c.label, "state": state,
            "state_label": STUDENT_STATE[state]["label"], "trend": trend, "message": message,
            "history": history,
            "progressed_since": first_seen["session"] if first_seen and STATE_RANK[state] > STATE_RANK[
                first_seen["state"]] else None,
        })

    counts = {k: sum(1 for c in out_comps if c["state"] == k) for k in STATE_RANK}
    return {
        "course": {"code": course.code, "label": course.label},
        "chapter": {"code": pack_row.code, "title": pack_row.title,
                    "level": (pack_row.level or {}).get("target")},
        "sessions": [{"code": x.code, "label": x.label, "date": x.date} for x in sessions
                     if any(x.id in v for v in by_comp.values())],
        "counts": counts,
        "headline": _headline(counts, out_comps),
        "competencies": out_comps,
    }


def _headline(counts: dict[str, int], comps: list[dict]) -> str:
    total = len(comps)
    if total == 0:
        return "Ce chapitre n'a pas encore de compétences publiées."
    if counts["not_observed"] == total:
        return "Ce chapitre commence : tes premiers exercices montreront où tu en es."
    parts = []
    if counts["mastered"]:
        parts.append(f"{counts['mastered']} compétence{'s' if counts['mastered'] > 1 else ''} "
                     f"acquise{'s' if counts['mastered'] > 1 else ''} sur {total}")
    if counts["in_progress"]:
        parts.append(f"{counts['in_progress']} en bonne voie")
    text = "Tu as " + " et ".join(parts) + "." if parts else "Tu as commencé ce chapitre."
    ups = sum(1 for c in comps if c["progressed_since"])
    if ups:
        text += f" Tu as progressé sur {ups} compétence{'s' if ups > 1 else ''} depuis le début."
    if counts["fragile"]:
        text += " Le résumé de cours t'aide à consolider le reste."
    return text


def student_progress(db: Session, student: m.User, courses: list[m.Course],
                     published_only: bool = True) -> list[dict[str, Any]]:
    out = []
    for course in courses:
        for pack_row in course_packs(db, course, published_only):
            out.append(chapter_progress(db, student, course, pack_row))
    return out


# --------------------------------------------------------------------------- résumé de cours
def difficulties(db: Session, student: m.User, course: m.Course, pack_row: m.ChapterPack,
                 upto: list[uuid.UUID]) -> tuple[set[str], set[str]]:
    """Erreurs types de l'élève à la fin de la séance choisie : encore actives (hypothèse ouverte,
    confirmée, en résolution, signalée) et surmontées (résolues)."""
    mis_code = {r.id: r.code for r in db.scalars(select(m.Misconception).where(m.Misconception.pack_id == pack_row.id))}
    active, overcome = set(), set()
    for d in db.scalars(select(m.Diagnostic).where(m.Diagnostic.student_id == student.id,
                                                   m.Diagnostic.course_id == course.id)):
        if d.misconception_id not in mis_code:
            continue
        status = diagnostic_status_at(db, d, upto)
        if status in ACTIVE_DIAGNOSTIC:
            active.add(mis_code[d.misconception_id])
        elif status == "resolved":
            overcome.add(mis_code[d.misconception_id])
    return active, overcome - active


def _example_out(engine, mt: s.Method, k: int, ex: s.WorkedExample) -> dict[str, Any] | None:
    """Exemple résolu revérifié par le moteur ; None s'il ne passe pas (il n'est alors pas montré)."""
    act = ex.as_activity(mt.example_code(k), mt.competencies)
    if engine.check_activity(act):
        return None
    nl = ex.expected.get("number_line")
    return {
        "title": ex.title, "statement": ex.statement,
        "lines": [{"text": line, "comment": ex.comments[i] if i < len(ex.comments) else None}
                  for i, line in enumerate(ex.worked_solution)],
        "solution": ex.expected.get("solution"),
        "number_line": nl,
        "conclusion": ex.conclusion,
        "check": engine.solution_check(act),
        "verified_by": f"{engine.id}@{engine.version}",
    }


def chapter_summary(db: Session, student: m.User, course: m.Course, pack_row: m.ChapterPack,
                    session: str | None = None) -> dict[str, Any]:
    pack = load_pack_cached(db, pack_row)
    engine = get_engine(pack.manifest.domain_engine.id)
    progress = chapter_progress(db, student, course, pack_row, session)
    state_of = {c["code"]: c["state"] for c in progress["competencies"]}
    label_of = {c["code"]: c["label"] for c in progress["competencies"]}
    _, upto = pick_session(sessions_of(db, course), session)
    active, overcome = difficulties(db, student, course, pack_row, upto)

    concepts = [c for c in db.scalars(select(m.Concept).where(m.Concept.pack_id == pack_row.id)
                                      .order_by(m.Concept.code)) if publishable(c)]
    method_rows = sorted((r for r in db.scalars(select(m.Method).where(m.Method.pack_id == pack_row.id))
                          if publishable(r)), key=lambda r: (r.order, r.code))

    methods, essentials, focus_tips = [], [], []
    for row in method_rows:
        mt = pack.methods.get(row.code)
        if mt is None:
            continue
        if mt.kind == "essential":
            essentials.append({"code": mt.id, "label": mt.label, "points": mt.steps, "source": mt.source_ref})
            continue
        tips = []
        for tip in mt.tips:
            hit = sorted(set(tip.misconceptions) & active)
            tips.append({"text": tip.text, "for_you": bool(hit),
                         "overcome": not hit and bool(set(tip.misconceptions) & overcome)})
            if hit and tip.text not in (t["text"] for t in focus_tips):
                focus_tips.append({"text": tip.text, "method": mt.label})
        comps = [c for c in mt.competencies if c in state_of]
        weak = [c for c in comps if state_of[c] in ("fragile", "in_progress")]
        examples = [x for k, ex in enumerate(mt.examples) if (x := _example_out(engine, mt, k, ex))]
        methods.append({
            "code": mt.id, "label": mt.label, "summary": mt.summary, "steps": mt.steps,
            "tips": sorted(tips, key=lambda t: (not t["for_you"], not t["overcome"])),
            "examples": examples,
            "competencies": [{"code": c, "label": label_of[c], "state": state_of[c]} for c in comps],
            "for_you": any(t["for_you"] for t in tips) or bool(weak),
            "source": mt.source_ref,
        })
    return {
        "course": progress["course"],
        "chapter": progress["chapter"],
        "objectives": [{"code": c["code"], "label": c["label"], "state": c["state"],
                        "state_label": c["state_label"]} for c in progress["competencies"]],
        "essentials": essentials,
        "vocabulary": [{"label": c.label, "definition": c.definition} for c in concepts],
        "focus": focus_tips,
        "methods": methods,
    }
