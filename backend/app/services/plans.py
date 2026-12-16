"""Progressions partagées (docs/14) : un enseignant × un niveau × une matière × une année.

Toutes les classes d'un enseignant de même niveau, dans la même matière, partagent une progression : mêmes
sous-dossiers, mêmes chapitres, même ordre. Chaque chapitre est ensuite publié classe par classe (`course_pack`).
La progression d'un cours se recalcule à chaque accès (`ensure_plan`) : si le responsable change l'enseignant ou
le niveau d'une classe, la classe rejoint la bonne progression, et ses chapitres y sont ajoutés s'il le faut.
Rien n'est jamais supprimé : une ancienne progression garde ses sous-dossiers et ses chapitres.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m


def plan_key(db: Session, course: m.Course) -> dict:
    """Établissement × niveau × matière × enseignant principal. L'année n'en fait PAS partie : des classes du même
    niveau créées avant et après l'ouverture d'une année partagent la progression, et l'enseignant la retrouve
    l'année suivante (la publication, elle, reste propre à chaque classe)."""
    g = db.get(m.Group, course.group_id) if course.group_id else None
    return {"institution_id": course.institution_id, "level": g.level if g else None,
            "discipline": course.discipline, "owner_id": course.teacher_id}


def _find(db: Session, key: dict) -> m.TeachingPlan | None:
    q = select(m.TeachingPlan)
    for col, value in key.items():
        attr = getattr(m.TeachingPlan, col)
        q = q.where(attr.is_(None) if value is None else attr == value)
    return db.scalar(q.order_by(m.TeachingPlan.created_at).limit(1))


def ensure_plan(db: Session, course: m.Course) -> m.TeachingPlan:
    """Progression du cours, créée ou rejointe si besoin ; les chapitres de la classe et de la progression sont
    mis en commun (un chapitre nouveau pour la classe y arrive en brouillon)."""
    key = plan_key(db, course)
    plan = db.get(m.TeachingPlan, course.plan_id) if course.plan_id else None
    if plan is None or any(getattr(plan, k) != v for k, v in key.items()):
        plan = _find(db, key)
        if plan is None:
            g = db.get(m.Group, course.group_id) if course.group_id else None
            plan = m.TeachingPlan(**key, school_year_id=g.school_year_id if g else None)
            db.add(plan)
            db.flush()
        course.plan_id = plan.id
        # Une classe qui rejoint une progression reçoit aussi ses documents (liens, pas de copie).
        others = select(m.Course.id).where(m.Course.plan_id == plan.id, m.Course.id != course.id)
        shared = set(db.scalars(select(m.ResourceCourse.resource_id).where(m.ResourceCourse.course_id.in_(others))))
        mine = set(db.scalars(select(m.ResourceCourse.resource_id).where(m.ResourceCourse.course_id == course.id)))
        for rid in shared - mine:
            db.add(m.ResourceCourse(resource_id=rid, course_id=course.id))
    in_plan = set(db.scalars(select(m.PlanChapter.pack_id).where(m.PlanChapter.plan_id == plan.id)))
    in_course = {cp.pack_id: cp for cp in db.scalars(select(m.CoursePack).where(m.CoursePack.course_id == course.id))}
    last = db.scalar(select(func.max(m.PlanChapter.position)).where(m.PlanChapter.plan_id == plan.id))
    for pack_id in in_course.keys() - in_plan:
        last = (last + 1) if last is not None else 0
        db.add(m.PlanChapter(plan_id=plan.id, pack_id=pack_id, position=last))
    for pack_id in in_plan - in_course.keys():
        pack = db.get(m.ChapterPack, pack_id)
        db.add(m.CoursePack(course_id=course.id, pack_id=pack_id, pack_version=pack.version, status="draft"))
    db.flush()
    return plan


def plan_courses(db: Session, plan: m.TeachingPlan) -> list[m.Course]:
    return list(db.scalars(select(m.Course).where(m.Course.plan_id == plan.id).order_by(m.Course.label)))


def ordered_chapters(db: Session, course: m.Course):
    """(CoursePack, ChapterPack, PlanChapter | None) du cours, dans l'ordre de sa progression."""
    return db.execute(
        select(m.CoursePack, m.ChapterPack, m.PlanChapter)
        .join(m.ChapterPack, m.ChapterPack.id == m.CoursePack.pack_id)
        .outerjoin(m.PlanChapter, (m.PlanChapter.pack_id == m.CoursePack.pack_id)
                   & (m.PlanChapter.plan_id == course.plan_id))
        .where(m.CoursePack.course_id == course.id)
        .order_by(m.PlanChapter.position.nulls_last(), m.ChapterPack.code)).all()


# ------------------------------------------------------------------ documents partagés
def resources_of(course: m.Course):
    """Condition SQL : documents qui servent cette classe (déposés pour elle ou partagés avec elle)."""
    linked = select(m.ResourceCourse.resource_id).where(m.ResourceCourse.course_id == course.id)
    return m.Resource.id.in_(linked) | (m.Resource.course_id == course.id)


def resource_classes(db: Session, res: m.Resource) -> list[m.Course]:
    ids = set(db.scalars(select(m.ResourceCourse.course_id).where(m.ResourceCourse.resource_id == res.id)))
    if res.course_id:
        ids.add(res.course_id)
    return list(db.scalars(select(m.Course).where(m.Course.id.in_(ids)).order_by(m.Course.label))) if ids else []


def share_resource(db: Session, res: m.Resource, courses: list[m.Course]) -> None:
    """Classes servies par le document (remplace la liste). Aucune copie : un seul document, plusieurs liens."""
    for rc in db.scalars(select(m.ResourceCourse).where(m.ResourceCourse.resource_id == res.id)):
        db.delete(rc)
    db.flush()
    for c in {c.id: c for c in courses}.values():
        db.add(m.ResourceCourse(resource_id=res.id, course_id=c.id))
    db.flush()
