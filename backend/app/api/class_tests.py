"""Contrôles préparés avec NEORYS et passés dans Moodle (docs/29-controles-moodle.md).

Le prof coche des compétences, NEORYS propose les questions et dit pourquoi, le prof modifie puis valide ; la
version validée se télécharge en Moodle XML (import guidé dans la banque de questions du cours). Les résultats
sont lus avec les notes Moodle, ou tout de suite par « Lire les résultats maintenant ».
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import get_course
from app.auth.deps import can_access_course, require_roles
from app.db import get_db
from app.services import class_tests as ct
from app.services import lti, moodle

router = APIRouter(prefix="/api/class-tests", tags=["contrôles Moodle"])
teacher = require_roles("teacher", "admin")


def _fail(exc: ct.ClassTestError | moodle.MoodleError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


def _course(db: Session, user: m.User, code: str) -> m.Course:
    crs = get_course(db, code)
    if not can_access_course(db, user, crs):
        raise HTTPException(403, "Accès refusé à ce cours")
    return crs


def _test(db: Session, user: m.User, test_id: str) -> m.ClassTest:
    try:
        t = db.get(m.ClassTest, uuid.UUID(test_id))
    except ValueError:
        t = None
    if t is None:
        raise HTTPException(404, "Contrôle inconnu")
    _course(db, user, db.get(m.Course, t.course_id).code)
    return t


def _platform(db: Session, crs: m.Course) -> tuple[m.LtiPlatform, str] | None:
    for p in db.scalars(select(m.LtiPlatform).where(m.LtiPlatform.institution_id == crs.institution_id,
                                                    m.LtiPlatform.active.is_(True))):
        ctx = db.scalar(select(m.ExternalRef.value).where(m.ExternalRef.system == lti.provider_of(p),
                                                          m.ExternalRef.object_type == "course",
                                                          m.ExternalRef.object_id == crs.id))
        if ctx:
            return p, ctx
    return None


@router.get("/courses/{course_code}")
def course_tests(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    """Contrôles du cours, compétences du chapitre de travail et état de la classe (pour choisir)."""
    crs = _course(db, user, course_code)
    try:
        pack_row, pack, _ = ct._pack_and_engine(db, crs)
    except ct.ClassTestError as exc:
        return {"available": False, "reason": str(exc), "tests": [], "competencies": []}
    snap = ct.class_snapshot(db, crs, pack_row)
    tests = db.scalars(select(m.ClassTest).where(m.ClassTest.course_id == crs.id)
                       .order_by(m.ClassTest.created_at.desc()))
    linked = _platform(db, crs)
    return {"available": True, "chapter": pack_row.title, "students": snap["students"],
            "moodle": {"linked": linked is not None, "name": linked[0].name if linked else None,
                       "course_url": f"{linked[0].issuer}/course/view.php?id={linked[1]}" if linked else None},
            "competencies": [{"code": c.id, "label": c.label, "weak": snap["weak"].get(c.id, 0),
                              "questions": len(ct._candidates(pack, c.id))} for c in pack.competencies.values()],
            "tests": [ct.out(t) for t in tests]}


class ProposeIn(BaseModel):
    competencies: list[str] = Field(min_length=1, max_length=ct.MAX_COMPETENCIES)
    title: str | None = None


@router.post("/courses/{course_code}", status_code=201)
def propose(course_code: str, body: ProposeIn, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    crs = _course(db, user, course_code)
    try:
        t = ct.propose(db, crs, body.competencies, user, body.title)
    except ct.ClassTestError as exc:
        raise _fail(exc) from exc
    db.add(m.AuditLog(actor=f"user:{user.username}", action="class_test.propose", object_type="class_test",
                      object_id=t.id, details={"competencies": t.competencies}))
    db.commit()
    return ct.out(t)


@router.get("/{test_id}")
def get_test(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    return ct.out(_test(db, user, test_id))


@router.get("/{test_id}/alternatives")
def alternatives(test_id: str, competency: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    try:
        return ct.alternatives(db, _test(db, user, test_id), competency)
    except ct.ClassTestError as exc:
        raise _fail(exc) from exc


class QuestionIn(BaseModel):
    activity: str
    competency: str
    points: float = 2
    relation: str | None = None
    reason: str | None = None


class UpdateIn(BaseModel):
    title: str | None = None
    questions: list[QuestionIn] = Field(min_length=1, max_length=40)


@router.put("/{test_id}")
def update(test_id: str, body: UpdateIn, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    t = _test(db, user, test_id)
    try:
        ct.update(db, t, body.title, [q.model_dump() for q in body.questions])
    except ct.ClassTestError as exc:
        db.rollback()
        raise _fail(exc) from exc
    db.commit()
    return ct.out(t)


@router.post("/{test_id}/validate")
def validate(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    t = ct.validate(db, _test(db, user, test_id), user)
    db.add(m.AuditLog(actor=f"user:{user.username}", action="class_test.validate", object_type="class_test",
                      object_id=t.id, details={"questions": len(t.questions)}))
    db.commit()
    return ct.out(t)


@router.delete("/{test_id}", status_code=204)
def delete(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    t = _test(db, user, test_id)
    if t.status != "draft":
        raise HTTPException(409, "Un contrôle validé est gardé : ses résultats en dépendent.")
    db.delete(t)
    db.commit()
    return Response(status_code=204)


@router.get("/{test_id}/moodle.xml")
def moodle_file(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    t = _test(db, user, test_id)
    try:
        data = ct.moodle_xml(t)
    except ct.ClassTestError as exc:
        raise _fail(exc) from exc
    return Response(data, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="neorys-{t.ref}.xml"'})


@router.get("/{test_id}/results")
def results(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)) -> dict[str, Any]:
    return ct.results(db, _test(db, user, test_id))


@router.post("/{test_id}/read")
def read_now(test_id: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    """Lit tout de suite les résultats Moodle du cours (sinon : à chaque lecture des notes, et chaque nuit)."""
    t = _test(db, user, test_id)
    crs = db.get(m.Course, t.course_id)
    linked = _platform(db, crs)
    if linked is None:
        raise HTTPException(409, "Ce cours n'est pas encore rattaché à un cours Moodle : ouvre NEORYS une fois "
                                 "depuis le bouton « Mon tuteur » du cours Moodle.")
    try:
        report = ct.read_results(db, linked[0], crs, linked[1])
    except (ct.ClassTestError, moodle.MoodleError) as exc:
        db.rollback()
        raise _fail(exc) from exc
    db.commit()
    return {"report": report, **ct.results(db, t)}
