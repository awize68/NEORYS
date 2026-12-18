"""Relevé de notes (espace Vie de classe) : les notes de l'élève rangées par matière, avec sa moyenne et celle de la
classe. Pas de rang (à discuter avec chaque établissement), pas encore de coefficients (lot VC2).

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


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 2) if xs else None


def report(db: Session, student: m.User, *, for_parent: bool = False) -> dict[str, Any]:
    from app.services import moodle
    from app.services.student_view import student_courses

    scale = moodle.scale_of(db, student.institution_id)
    show_avg = bool(st.resolve(db, "grades.class_average", student.institution_id).value)
    courses = {c.id: c for c in student_courses(db, student)}
    rows = db.execute(
        select(m.GradeRecord, m.GradeItem, m.Course).join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
        .join(m.Course, m.Course.id == m.GradeItem.course_id).where(m.GradeRecord.student_id == student.id)
        .order_by(m.GradeRecord.graded_at.asc().nulls_last(), m.GradeRecord.created_at.asc())).all()
    by_course: dict[Any, list] = defaultdict(list)
    for rec, item, crs in rows:
        courses.setdefault(crs.id, crs)
        by_course[crs.id].append((rec, item))

    subjects = []
    for crs in sorted(courses.values(), key=lambda c: (_subject_label(db, c), c.code)):
        teacher = db.get(m.User, crs.teacher_id) if crs.teacher_id else None
        # Matière couverte par NEORYS (au moins un chapitre publié) : ses notes sous le seuil ont un parcours de
        # révision avec le tuteur. Les autres matières figurent au relevé sans ce lien.
        neorys = db.scalar(select(func.count()).select_from(m.CoursePack).where(
            m.CoursePack.course_id == crs.id, m.CoursePack.status == "published")) > 0
        grades = []
        for rec, item in by_course.get(crs.id, []):
            below = rec.score < scale.pass_mark
            avg = db.scalar(select(func.avg(m.GradeRecord.score)).where(m.GradeRecord.item_id == item.id)) \
                if show_avg else None
            g: dict[str, Any] = {"id": str(rec.id), "name": item.name, "score": rec.score,
                                 "at": rec.graded_at or rec.created_at, "below": below,
                                 "done": rec.remediation_done_at is not None,
                                 "class_average": round(float(avg), 1) if avg is not None else None}
            if below and neorys and for_parent and rec.remediation_done_at is None:
                try:
                    g["progress"] = moodle.plan(db, student, str(rec.id), touch=False)["progress"]
                except Exception:  # noqa: BLE001  (chapitre sans exercice jouable : pas d'avancement à montrer)
                    g["progress"] = None
            grades.append(g)
        class_avg = None
        if show_avg and grades:
            # Moyenne de la classe dans la matière : moyenne des moyennes de chaque élève noté.
            per_student = db.execute(
                select(func.avg(m.GradeRecord.score)).join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
                .where(m.GradeItem.course_id == crs.id).group_by(m.GradeRecord.student_id)).scalars().all()
            class_avg = _mean([float(x) for x in per_student])
        subjects.append({"code": crs.code, "label": _subject_label(db, crs), "course": crs.label,
                         "teacher": teacher.display_name if teacher else None, "neorys": neorys,
                         "average": _mean([g["score"] for g in grades]), "class_average": class_avg,
                         "grades": grades})
    averages = [s["average"] for s in subjects if s["average"] is not None]
    return {"max": scale.max, "pass_mark": scale.pass_mark, "class_average": show_avg,
            "average": _mean(averages), "subjects": subjects}
