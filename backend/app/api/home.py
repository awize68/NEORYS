"""Tableau de bord unique (lot S2) : Classe → Matière → Chapitres.

  - enseignant : « Mes classes », une carte par enseignement (classe × matière), puis ses chapitres dans
    l'ordre de sa progression, avec leur état (brouillon, à valider, publié) ;
  - élève : une tuile par matière, avec les chapitres publiés par son enseignant.
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import get_course
from app.auth.deps import can_access_course, current_user
from app.db import get_db
from app.models.organization import CHAPTER_STATUSES
from app.services.student_view import course_packs
from app.tenancy import settings as st

router = APIRouter(prefix="/api", tags=["tableau de bord unique"])


def _subject_label(db: Session, course: m.Course) -> str:
    cat = st.resolve(db, "subjects.catalog", course.institution_id).value or []
    return next((s["label"] for s in cat if s["code"] == course.discipline), course.discipline.capitalize())


def _teacher_courses(db: Session, user: m.User) -> list[m.Course]:
    co = select(m.CourseTeacher.course_id).where(m.CourseTeacher.user_id == user.id)
    q = select(m.Course).where((m.Course.teacher_id == user.id) | m.Course.id.in_(co))
    if user.role == "admin":
        q = select(m.Course).where(m.Course.institution_id == user.institution_id)
    return list(db.scalars(q.order_by(m.Course.label)))


def _chapters(db: Session, course: m.Course, published_only: bool = False) -> list[dict]:
    rows = db.execute(select(m.CoursePack, m.ChapterPack).join(m.ChapterPack, m.ChapterPack.id == m.CoursePack.pack_id)
                      .where(m.CoursePack.course_id == course.id)
                      .order_by(m.CoursePack.position, m.ChapterPack.code)).all()
    return [{"code": p.code, "title": p.title, "status": cp.status, "position": cp.position,
             "published_at": cp.published_at} for cp, p in rows if not published_only or cp.status == "published"]


def _level(db: Session, c: m.Course, g: m.Group | None) -> dict | None:
    if g is None or not g.level:
        return None
    cat = st.resolve(db, "levels.catalog", c.institution_id).value or []
    i = next((k for k, x in enumerate(cat) if x["code"] == g.level), None)
    return {"code": g.level, "label": cat[i]["label"] if i is not None else g.level,
            "order": i if i is not None else len(cat)}


def _course_card(db: Session, c: m.Course) -> dict:
    g = db.get(m.Group, c.group_id) if c.group_id else None
    students = db.scalar(select(func.count()).select_from(m.GroupMember).where(m.GroupMember.group_id == c.group_id)) \
        if g else 0
    return {"code": c.code, "label": c.label, "subject": {"code": c.discipline, "label": _subject_label(db, c)},
            "group": {"label": g.label, "level": g.level} if g else None, "students": students,
            "level": _level(db, c, g)}


@router.get("/home")
def home(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    if user.role == "student":
        courses = list(db.scalars(select(m.Course).join(m.GroupMember, m.GroupMember.group_id == m.Course.group_id)
                                  .where(m.GroupMember.user_id == user.id).order_by(m.Course.label)))
        tiles = []
        for c in courses:
            teacher = db.get(m.User, c.teacher_id) if c.teacher_id else None
            tiles.append({**_course_card(db, c), "teacher": teacher.display_name if teacher else None,
                          "chapters": _chapters(db, c, published_only=True)})
        return {"role": "student", "subjects": tiles}
    return {"role": user.role,
            "classes": [{**_course_card(db, c), "chapters": _chapters(db, c)} for c in _teacher_courses(db, user)]}


def _own_course(db: Session, user: m.User, code: str) -> m.Course:
    crs = get_course(db, code)
    if user.role == "student" or not can_access_course(db, user, crs):
        raise HTTPException(403, "Réservé aux enseignants de ce cours")
    return crs


@router.get("/courses/{course_code}/chapters")
def chapters(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Chapitres de l'enseignement, et chapitres de la même matière qu'on peut y ajouter."""
    crs = _own_course(db, user, course_code)
    used = {p.id for p in course_packs(db, crs)}
    available = db.scalars(select(m.ChapterPack).where(m.ChapterPack.discipline == crs.discipline)
                           .order_by(m.ChapterPack.title))
    return {"course": _course_card(db, crs), "chapters": _chapters(db, crs),
            "available": [{"code": p.code, "title": p.title} for p in available if p.id not in used]}


class AddChapterIn(BaseModel):
    pack: str


@router.post("/courses/{course_code}/chapters", status_code=201)
def add_chapter(course_code: str, body: AddChapterIn, db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    """Ajoute un chapitre existant de la matière, en brouillon, à la fin de la progression."""
    crs = _own_course(db, user, course_code)
    pack = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == body.pack))
    if pack is None or pack.discipline != crs.discipline:
        raise HTTPException(404, "Chapitre inconnu pour cette matière")
    if db.get(m.CoursePack, (crs.id, pack.id)) is not None:
        raise HTTPException(409, "Chapitre déjà présent")
    last = db.scalar(select(func.max(m.CoursePack.position)).where(m.CoursePack.course_id == crs.id))
    db.add(m.CoursePack(course_id=crs.id, pack_id=pack.id, pack_version=pack.version, status="draft",
                        position=(last + 1) if last is not None else 0))
    db.commit()
    return {"chapters": _chapters(db, crs)}


class ChapterPatch(BaseModel):
    status: str | None = None
    move: int | None = None
    """-1 : remonter d'un cran ; +1 : descendre."""


@router.patch("/courses/{course_code}/chapters/{pack_code}")
def update_chapter(course_code: str, pack_code: str, body: ChapterPatch, db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    """Change l'état d'un chapitre (brouillon → à valider → publié) ou sa place dans la progression."""
    crs = _own_course(db, user, course_code)
    rows = list(db.execute(select(m.CoursePack, m.ChapterPack.code).join(m.ChapterPack)
                           .where(m.CoursePack.course_id == crs.id)
                           .order_by(m.CoursePack.position, m.ChapterPack.code)).all())
    idx = next((i for i, (_, code) in enumerate(rows) if code == pack_code), None)
    if idx is None:
        raise HTTPException(404, "Chapitre inconnu dans ce cours")
    cp = rows[idx][0]
    if body.status is not None:
        if body.status not in CHAPTER_STATUSES:
            raise HTTPException(422, "État inconnu")
        if body.status == "published" and cp.status != "published":
            cp.published_at = datetime.now(UTC)
        cp.status = body.status
        db.add(m.AuditLog(actor=f"user:{user.id}", action=f"chapter.{body.status}", object_type="course",
                          object_id=crs.id, details={"pack": pack_code}))
    if body.move:
        order = [r[0] for r in rows]
        j = max(0, min(len(order) - 1, idx + (1 if body.move > 0 else -1)))
        order.insert(j, order.pop(idx))
        for pos, row in enumerate(order):
            row.position = pos
    db.commit()
    return {"chapters": _chapters(db, crs)}
