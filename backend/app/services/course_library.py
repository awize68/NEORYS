"""Dossier « Cours » de l'élève (espace Vie de classe) : un dossier par matière, un sous-dossier par professeur, et
dans chaque sous-dossier les cours que ce professeur a rendus visibles. Chaque cours mène aussi au chapitre NEORYS
correspondant, pour s'exercer avec le tuteur.

Seuls les documents cochés « visible par les élèves » apparaissent, dans leur dernière version visible."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.services.plans import resources_of
from app.services.student_view import student_courses
from app.tenancy import settings as st


class LibraryError(Exception):
    def __init__(self, message: str, status: int = 404):
        super().__init__(message)
        self.status = status


def _subject_label(db: Session, course: m.Course) -> str:
    cat = st.resolve(db, "subjects.catalog", course.institution_id).value or []
    return next((s["label"] for s in cat if s["code"] == course.discipline), course.discipline.capitalize())


def _teachers(db: Session, course: m.Course) -> list[m.User]:
    ids = [course.teacher_id] if course.teacher_id else []
    ids += [u for u in db.scalars(select(m.CourseTeacher.user_id).where(m.CourseTeacher.course_id == course.id))
            if u not in ids]
    users = {u.id: u for u in db.scalars(select(m.User).where(m.User.id.in_(ids)))} if ids else {}
    return [users[i] for i in ids if i in users]


def _published(db: Session, course: m.Course) -> dict[uuid.UUID, m.ChapterPack]:
    rows = db.execute(select(m.ChapterPack).join(m.CoursePack, m.CoursePack.pack_id == m.ChapterPack.id)
                      .where(m.CoursePack.course_id == course.id, m.CoursePack.status == "published")).scalars()
    return {p.id: p for p in rows}


def visible_resources(db: Session, course: m.Course) -> list[m.Resource]:
    """Documents visibles par les élèves de cette classe : la dernière version visible de chaque document."""
    rows = db.scalars(select(m.Resource).where(resources_of(course), m.Resource.student_visible.is_(True))
                      .order_by(m.Resource.version.desc()))
    latest: dict[Any, m.Resource] = {}
    for r in rows:
        latest.setdefault(r.lineage_id or r.id, r)
    return sorted(latest.values(), key=lambda r: r.uploaded_at or r.created_at, reverse=True)


def _doc_out(r: m.Resource, chapters: dict[uuid.UUID, m.ChapterPack]) -> dict[str, Any]:
    ch = chapters.get(r.pack_id) if r.pack_id else None
    return {"id": str(r.id), "title": r.title, "filename": r.original_filename, "mime_type": r.mime_type,
            "size_bytes": r.size_bytes, "uploaded_at": r.uploaded_at, "version": r.version,
            "chapter": {"code": ch.code, "title": ch.title} if ch else None}


def _course_of(db: Session, student: m.User, code: str) -> m.Course:
    crs = next((c for c in student_courses(db, student) if c.code == code), None)
    if crs is None:
        raise LibraryError("Matière introuvable.")
    return crs


def library(db: Session, student: m.User) -> dict[str, Any]:
    """Les dossiers des matières de l'élève, avec le nombre de cours de chacune."""
    out = []
    for c in student_courses(db, student):
        teachers = _teachers(db, c)
        out.append({"code": c.code, "label": _subject_label(db, c), "course": c.label,
                    "teachers": [u.display_name for u in teachers], "documents": len(visible_resources(db, c))})
    out.sort(key=lambda s: (s["label"], s["code"]))
    return {"subjects": out}


def subject(db: Session, student: m.User, course_code: str) -> dict[str, Any]:
    """Une matière : un sous-dossier par professeur avec ses cours ; les documents sans auteur à part."""
    crs = _course_of(db, student, course_code)
    chapters = _published(db, crs)
    teachers = _teachers(db, crs)
    folders: dict[Any, dict[str, Any]] = {u.id: {"teacher": u.display_name, "documents": []} for u in teachers}
    other: list[dict[str, Any]] = []
    for r in visible_resources(db, crs):
        if r.uploaded_by in folders:
            folders[r.uploaded_by]["documents"].append(_doc_out(r, chapters))
        elif r.uploaded_by is not None:
            u = db.get(m.User, r.uploaded_by)
            folders[r.uploaded_by] = {"teacher": u.display_name if u else None, "documents": [_doc_out(r, chapters)]}
        else:
            other.append(_doc_out(r, chapters))
    return {"code": crs.code, "label": _subject_label(db, crs), "course": crs.label,
            "folders": list(folders.values()), "other": other,
            "chapters": [{"code": p.code, "title": p.title} for p in chapters.values()]}


def file_for(db: Session, student: m.User, resource_id: str) -> m.Resource:
    """Le fichier d'un cours, seulement s'il est visible dans une matière de l'élève."""
    try:
        rid = uuid.UUID(resource_id)
    except ValueError as exc:
        raise LibraryError("Cours introuvable.") from exc
    for c in student_courses(db, student):
        for r in visible_resources(db, c):
            if r.id == rid:
                return r
    raise LibraryError("Cours introuvable.")
