"""Tableau de bord unique (lot S2) : Classe → Matière → Chapitres.

  - enseignant : « Mes classes », une carte par enseignement (classe × matière), puis ses chapitres dans
    l'ordre de sa progression, avec leur état (brouillon, à valider, publié) ;
  - élève : une tuile par matière, avec les chapitres publiés par son enseignant.
"""
from __future__ import annotations

import uuid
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
from app.services import teacher_advice as ta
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
             "published_at": cp.published_at, "section": str(cp.section_id) if cp.section_id else None}
            for cp, p in rows if not published_only or cp.status == "published"]


def _sections(db: Session, course: m.Course, chapters: list[dict] | None = None) -> list[dict]:
    """Sous-dossiers du dossier, dans l'ordre. Avec `chapters` (vue élève) : seulement ceux qui ont un chapitre."""
    rows = db.scalars(select(m.CourseSection).where(m.CourseSection.course_id == course.id)
                      .order_by(m.CourseSection.position, m.CourseSection.title))
    used = {c["section"] for c in chapters} if chapters is not None else None
    return [{"id": str(x.id), "title": x.title} for x in rows if used is None or str(x.id) in used]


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
            chs = _chapters(db, c, published_only=True)
            tiles.append({**_course_card(db, c), "teacher": teacher.display_name if teacher else None,
                          "chapters": chs, "sections": _sections(db, c, chs)})
        return {"role": "student", "subjects": tiles}
    classes = []
    for c in _teacher_courses(db, user):
        open_advice = sum(1 for a in ta.refresh(db, c) if a.status == "open")
        classes.append({**_course_card(db, c), "chapters": _chapters(db, c), "advice_open": open_advice})
    db.commit()
    return {"role": user.role, "classes": classes}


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
    return {"course": _course_card(db, crs), "chapters": _chapters(db, crs), "sections": _sections(db, crs),
            "available": [{"code": p.code, "title": p.title} for p in available if p.id not in used]}


class AddChapterIn(BaseModel):
    pack: str
    section: str | None = None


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
    section = _section(db, crs, body.section) if body.section else None
    last = db.scalar(select(func.max(m.CoursePack.position)).where(m.CoursePack.course_id == crs.id))
    db.add(m.CoursePack(course_id=crs.id, pack_id=pack.id, pack_version=pack.version, status="draft",
                        position=(last + 1) if last is not None else 0, section_id=section.id if section else None))
    db.commit()
    return {"chapters": _chapters(db, crs)}


class ChapterPatch(BaseModel):
    status: str | None = None
    move: int | None = None
    """-1 : remonter d'un cran ; +1 : descendre (parmi les chapitres du même sous-dossier)."""
    section: str | None = None
    """Sous-dossier où ranger le chapitre ; null (envoyé explicitement) : à la racine du dossier."""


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
    if "section" in body.model_fields_set:
        cp.section_id = _section(db, crs, body.section).id if body.section else None
    if body.move:
        order = [r[0] for r in rows]
        siblings = [r for r in order if r.section_id == cp.section_id]
        k = siblings.index(cp)
        j = max(0, min(len(siblings) - 1, k + (1 if body.move > 0 else -1)))
        siblings.insert(j, siblings.pop(k))
        it = iter(siblings)
        order = [next(it) if r.section_id == cp.section_id else r for r in order]
        for pos, row in enumerate(order):
            row.position = pos
    db.commit()
    return {"chapters": _chapters(db, crs)}


# ------------------------------------------------------------------ sous-dossiers (gérés par l'enseignant)
def _section(db: Session, crs: m.Course, section_id: str) -> m.CourseSection:
    try:
        sec = db.get(m.CourseSection, uuid.UUID(section_id))
    except ValueError:
        sec = None
    if sec is None or sec.course_id != crs.id:
        raise HTTPException(404, "Sous-dossier inconnu dans ce dossier")
    return sec


class SectionIn(BaseModel):
    title: str


class SectionPatch(BaseModel):
    title: str | None = None
    move: int | None = None


def _title(db: Session, crs: m.Course, title: str, except_id: uuid.UUID | None = None) -> str:
    title = " ".join(title.split())
    if not 1 <= len(title) <= 120:
        raise HTTPException(422, "Nom de sous-dossier vide ou trop long")
    clash = db.scalar(select(m.CourseSection).where(m.CourseSection.course_id == crs.id,
                                                    func.lower(m.CourseSection.title) == title.lower()))
    if clash is not None and clash.id != except_id:
        raise HTTPException(409, "Un sous-dossier porte déjà ce nom")
    return title


@router.post("/courses/{course_code}/sections", status_code=201)
def add_section(course_code: str, body: SectionIn, db: Session = Depends(get_db),
                user: m.User = Depends(current_user)):
    """Crée un sous-dossier (ex. « Physique », « Analyse ») à la fin du dossier de la matière."""
    crs = _own_course(db, user, course_code)
    last = db.scalar(select(func.max(m.CourseSection.position)).where(m.CourseSection.course_id == crs.id))
    sec = m.CourseSection(course_id=crs.id, title=_title(db, crs, body.title),
                          position=(last + 1) if last is not None else 0)
    db.add(sec)
    db.commit()
    return {"id": str(sec.id), "sections": _sections(db, crs)}


@router.patch("/courses/{course_code}/sections/{section_id}")
def update_section(course_code: str, section_id: str, body: SectionPatch, db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    """Renomme un sous-dossier ou change sa place."""
    crs = _own_course(db, user, course_code)
    sec = _section(db, crs, section_id)
    if body.title is not None:
        sec.title = _title(db, crs, body.title, except_id=sec.id)
    if body.move:
        order = list(db.scalars(select(m.CourseSection).where(m.CourseSection.course_id == crs.id)
                                .order_by(m.CourseSection.position, m.CourseSection.title)))
        k = order.index(sec)
        j = max(0, min(len(order) - 1, k + (1 if body.move > 0 else -1)))
        order.insert(j, order.pop(k))
        for pos, row in enumerate(order):
            row.position = pos
    db.commit()
    return {"sections": _sections(db, crs)}


@router.delete("/courses/{course_code}/sections/{section_id}")
def delete_section(course_code: str, section_id: str, db: Session = Depends(get_db),
                   user: m.User = Depends(current_user)):
    """Supprime un sous-dossier VIDE. Un sous-dossier qui contient des chapitres (et donc, peut-être, le travail
    des élèves) n'est jamais supprimé : l'enseignant déplace d'abord ses chapitres."""
    crs = _own_course(db, user, course_code)
    sec = _section(db, crs, section_id)
    n = db.scalar(select(func.count()).select_from(m.CoursePack).where(m.CoursePack.section_id == sec.id))
    if n:
        raise HTTPException(409, f"Ce sous-dossier contient {n} chapitre(s) : déplacez-les avant de le supprimer")
    db.delete(sec)
    db.commit()
    return {"sections": _sections(db, crs)}


# --------------------------------------------------------------------------- conseils à l'enseignant (S2 bis)
def _advice_out(db: Session, crs: m.Course, a: m.TeacherAdvice) -> dict:
    out = {"id": str(a.id), "kind": a.kind, "target": a.target_code, "status": a.status,
           "share_at_open": a.share_at_open, "students": len(a.students_at_open), "aid": a.aid, "note": a.note,
           "opened_at": a.created_at, "decided_at": a.decided_at, **ta.aids(db, crs, a)}
    if a.status == "accepted":
        out["effect"] = {"before": a.share_at_decision, "now": ta.current_share(db, crs, a)}
    return out


@router.get("/courses/{course_code}/advice")
def advice(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Conseils pour la classe : difficultés partagées ouvertes, et aides déjà lancées avec leur effet."""
    crs = _own_course(db, user, course_code)
    rows = ta.refresh(db, crs)
    db.commit()
    return {"open": [_advice_out(db, crs, a) for a in rows if a.status == "open"],
            "followed": [_advice_out(db, crs, a) for a in rows if a.status == "accepted"]}


class DecisionIn(BaseModel):
    decision: str
    aid: str | None = None
    note: str | None = None


@router.post("/courses/{course_code}/advice/{advice_id}/decision")
def advice_decision(course_code: str, advice_id: str, body: DecisionIn, db: Session = Depends(get_db),
                    user: m.User = Depends(current_user)):
    """L'enseignant accepte une aide, reporte ou écarte le conseil. Rien n'est envoyé aux élèves sans lui."""
    import uuid as _uuid

    crs = _own_course(db, user, course_code)
    a = db.get(m.TeacherAdvice, _uuid.UUID(advice_id))
    if a is None or a.course_id != crs.id:
        raise HTTPException(404, "Conseil inconnu")
    if a.status != "open":
        raise HTTPException(409, "Conseil déjà traité")
    try:
        assigned = ta.decide(db, crs, a, body.decision, user, body.aid, body.note)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"status": a.status, "assigned": assigned}
