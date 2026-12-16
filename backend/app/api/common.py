"""Requêtes de lecture partagées par les routes de l'API."""
from __future__ import annotations

import uuid
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.packs.loader import pack_from_db
from app.packs.schema import Pack

STATE_LABELS = {"not_observed": "Non observée", "fragile": "Fragile", "in_progress": "En cours",
                "mastered": "Maîtrisée"}


def get_course(db: Session, code: str) -> m.Course:
    c = db.scalar(select(m.Course).where(m.Course.code == code))
    if c is None:
        raise HTTPException(404, f"Cours inconnu : {code}")
    return c


def course_pack_row(db: Session, course: m.Course) -> m.ChapterPack:
    # Chapitre de travail : le dernier chapitre publié de la progression, sinon le premier chapitre.
    pid = db.scalar(select(m.CoursePack.pack_id)
                    .outerjoin(m.PlanChapter, (m.PlanChapter.pack_id == m.CoursePack.pack_id)
                               & (m.PlanChapter.plan_id == course.plan_id))
                    .where(m.CoursePack.course_id == course.id)
                    .order_by((m.CoursePack.status == "published").desc(), m.PlanChapter.position.desc().nulls_last())
                    .limit(1))
    if pid is None:
        raise HTTPException(409, "Aucun pack associé à ce cours")
    return db.get(m.ChapterPack, pid)


_pack_cache: dict[tuple[str, str], Pack] = {}


def invalidate_pack_cache() -> None:
    """À appeler quand le référentiel change hors rechargement du pack (ex. fusion d'un élément extrait)."""
    _pack_cache.clear()


def load_pack_cached(db: Session, pack_row: m.ChapterPack) -> Pack:
    """Le référentiel ne change qu'au rechargement du pack : on le garde en mémoire par empreinte."""
    key = (pack_row.code, f"{pack_row.version}:{pack_row.source_checksum}:{pack_row.loaded_at}")
    if key not in _pack_cache:
        _pack_cache.clear()
        _pack_cache[key] = pack_from_db(db, pack_row.code)
    return _pack_cache[key]


def sessions_of(db: Session, course: m.Course) -> list[m.LearningSession]:
    return list(db.scalars(select(m.LearningSession).where(m.LearningSession.course_id == course.id)
                           .order_by(m.LearningSession.date, m.LearningSession.code)))


def pick_session(
    sessions: list[m.LearningSession], code: str | None
) -> tuple[m.LearningSession | None, list[uuid.UUID]]:
    """Séance demandée (par défaut la dernière) et identifiants des séances jusqu'à elle incluse."""
    if not sessions:
        return None, []
    if code is None:
        return sessions[-1], [s.id for s in sessions]
    for i, s in enumerate(sessions):
        if s.code == code:
            return s, [x.id for x in sessions[: i + 1]]
    raise HTTPException(404, f"Séance inconnue : {code}")


def students_of(db: Session, course: m.Course) -> list[m.User]:
    return list(db.scalars(select(m.User).join(m.GroupMember, m.GroupMember.user_id == m.User.id)
                           .where(m.GroupMember.group_id == course.group_id, m.User.role == "student")
                           .order_by(m.User.display_name)))


def profile_of(db: Session, student: m.User, course: m.Course) -> m.StudentProfile | None:
    return db.scalar(select(m.StudentProfile).where(m.StudentProfile.student_id == student.id,
                                                    m.StudentProfile.course_id == course.id))


def code_maps(db: Session, pack_row: m.ChapterPack) -> dict[str, dict[uuid.UUID, str]]:
    def cm(model):
        return {r.id: r.code for r in db.scalars(select(model).where(model.pack_id == pack_row.id))}

    return {"competency": cm(m.Competency), "misconception": cm(m.Misconception),
            "intervention": cm(m.Intervention), "activity": cm(m.Activity)}


def diagnostic_status_at(db: Session, diag: m.Diagnostic, session_ids: list[uuid.UUID]) -> str | None:
    """Statut d'un diagnostic tel qu'il était à la fin d'une séance (None s'il n'existait pas encore)."""
    trs = list(db.scalars(select(m.DiagnosticTransition).where(m.DiagnosticTransition.diagnostic_id == diag.id)
                          .order_by(m.DiagnosticTransition.at)))
    status = None
    for t in trs:
        if t.session_id in session_ids:
            status = t.to_status
    return status


@lru_cache
def user_label(display_name: str, pseudonym: str | None) -> str:
    return pseudonym or display_name
