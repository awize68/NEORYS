"""Relevé de notes (espace Vie de classe) : toutes les matières de l'élève et toutes les notes saisies par ses
professeurs, sans moyenne ni rang.

Le même relevé sert à l'élève et à ses parents. Seul l'élève reçoit les liens vers NEORYS (dossier de la matière,
parcours de révision d'une note sous le seuil) ; le parent voit l'avancement de ce parcours."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.tenancy import settings as st


def _subject_label(db: Session, course: m.Course) -> str:
    cat = st.resolve(db, "subjects.catalog", course.institution_id).value or []
    return next((s["label"] for s in cat if s["code"] == course.discipline), course.discipline.capitalize())


def report(db: Session, student: m.User, *, for_parent: bool = False) -> dict[str, Any]:
    """Toutes les matières de l'élève et, dans chacune, toutes les évaluations notées par le professeur, de la plus
    ancienne à la plus récente. Une évaluation que l'élève n'a pas (absence, pas encore rendue) apparaît sans note.
    Ni moyenne de l'élève, ni moyenne de la classe, ni rang."""
    from app.services import moodle
    from app.services.student_view import student_courses

    scale = moodle.scale_of(db, student.institution_id)
    courses = {c.id: c for c in student_courses(db, student)}
    mine = {rec.item_id: rec for rec in db.scalars(select(m.GradeRecord).where(m.GradeRecord.student_id == student.id))}
    if mine:
        for crs in db.scalars(select(m.Course).join(m.GradeItem, m.GradeItem.course_id == m.Course.id)
                              .where(m.GradeItem.id.in_(mine.keys()))):
            courses.setdefault(crs.id, crs)
    # Évaluations des matières de l'élève qui ont au moins une note saisie (dans sa classe).
    graded = select(m.GradeRecord.item_id).distinct()
    items = db.scalars(select(m.GradeItem).where(m.GradeItem.course_id.in_(courses.keys()), m.GradeItem.id.in_(graded))
                       ) if courses else []
    by_course: dict[Any, list] = defaultdict(list)
    for item in items:
        rec = mine.get(item.id)
        when = (rec.graded_at or rec.created_at) if rec else db.scalar(
            select(func.max(m.GradeRecord.graded_at)).where(m.GradeRecord.item_id == item.id))
        by_course[item.course_id].append((when, item, rec))

    subjects = []
    for crs in sorted(courses.values(), key=lambda c: (_subject_label(db, c), c.code)):
        teacher = db.get(m.User, crs.teacher_id) if crs.teacher_id else None
        # Matière couverte par NEORYS (au moins un chapitre publié) : ses notes sous le seuil ont un parcours de
        # révision avec le tuteur. Les autres matières figurent au relevé sans ce lien.
        neorys = db.scalar(select(func.count()).select_from(m.CoursePack).where(
            m.CoursePack.course_id == crs.id, m.CoursePack.status == "published")) > 0
        grades = []
        for when, item, rec in sorted(by_course.get(crs.id, []), key=lambda x: (x[0] is None, x[0] or 0, x[1].name)):
            if rec is None:
                grades.append({"id": None, "name": item.name, "score": None, "at": when, "below": False,
                               "done": False})
                continue
            below = rec.score < scale.pass_mark
            g: dict[str, Any] = {"id": str(rec.id), "name": item.name, "score": rec.score, "at": when,
                                 "below": below, "done": rec.remediation_done_at is not None}
            if below and neorys and for_parent and rec.remediation_done_at is None:
                try:
                    g["progress"] = moodle.plan(db, student, str(rec.id), touch=False)["progress"]
                except Exception:  # noqa: BLE001  (chapitre sans exercice jouable : pas d'avancement à montrer)
                    g["progress"] = None
            grades.append(g)
        subjects.append({"code": crs.code, "label": _subject_label(db, crs), "course": crs.label,
                         "teacher": teacher.display_name if teacher else None, "neorys": neorys, "grades": grades})
    return {"max": scale.max, "pass_mark": scale.pass_mark, "subjects": subjects}
