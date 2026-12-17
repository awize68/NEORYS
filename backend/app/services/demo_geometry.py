"""Démo de la fenêtre « Figure » : une classe de 6e, son professeur (durand), une élève (lea) et le chapitre
« Symétrie axiale et médiatrice ».

Ajout sans rien effacer (CLI `demo-geometry`) ; appelé aussi à la réinitialisation de la démo.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.config import get_settings
from app.packs.loader import load_pack
from app.services import plans
from app.tenancy.permissions import grant_default

PACK = "maths-symetrie-axiale-6e"
GROUP, COURSE, STUDENT, TEACHER = "G-6A", "CRS-MATH-6A", "U-S-D", "U-PROF-6"


def add(db: Session) -> list[str]:
    s = get_settings()
    inst = db.scalar(select(m.Institution).where(m.Institution.code == "INST-DEMO"))
    if inst is None:
        raise LookupError("Établissement de démonstration absent : lancez d'abord reset-demo.")
    out = []
    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == PACK))
    if pack_row is None:
        load_pack(db, s.data_dir / "packs" / PACK)
        pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == PACK))
        out.append(f"chapitre {PACK} chargé")
    teacher = db.scalar(select(m.User).where(m.User.code == TEACHER))
    if teacher is None:
        teacher = m.User(code=TEACHER, institution_id=inst.id, role="teacher", display_name="M. Durand (fictif)",
                         username="durand", password_hash=hash_password(s.demo_password))
        db.add(teacher)
        db.flush()
        grant_default(db, teacher)
        out.append("professeur « durand » créé (mot de passe de démonstration)")
    student = db.scalar(select(m.User).where(m.User.code == STUDENT))
    if student is None:
        student = m.User(code=STUDENT, institution_id=inst.id, role="student", display_name="Léa (élève 6e)",
                         username="lea", password_hash=hash_password(s.demo_password))
        db.add(student)
        db.flush()
        grant_default(db, student)
        out.append("élève « lea » créée (mot de passe de démonstration)")
    group = db.scalar(select(m.Group).where(m.Group.code == GROUP))
    if group is None:
        year = db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id))
        group = m.Group(code=GROUP, institution_id=inst.id, label="6e A (démo)", teacher_id=teacher.id,
                        school_year_id=year.id if year else None, level="6e")
        db.add(group)
        db.flush()
        db.add(m.GroupMember(group_id=group.id, user_id=student.id))
        out.append("classe 6e A créée")
    crs = db.scalar(select(m.Course).where(m.Course.code == COURSE))
    if crs is None:
        crs = m.Course(code=COURSE, institution_id=inst.id, discipline="mathematiques", label="Mathématiques — 6e A",
                       group_id=group.id, teacher_id=teacher.id)
        db.add(crs)
        db.flush()
        db.add(m.CourseTeacher(course_id=crs.id, user_id=teacher.id, role="main"))
        db.add(m.CoursePack(course_id=crs.id, pack_id=pack_row.id, pack_version=pack_row.version, status="published"))
        db.add(m.LearningSession(course_id=crs.id, code="S1", label="Séance 1 — Symétrie axiale",
                                 date=date(2027, 1, 12)))
        db.flush()
        plans.ensure_plan(db, crs)
        out.append("cours Mathématiques — 6e A créé, chapitre publié")
    db.flush()
    return out or ["déjà en place"]
