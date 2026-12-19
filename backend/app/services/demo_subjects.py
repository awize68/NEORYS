"""Démo de l'espace Vie de classe : les autres matières des classes de démonstration, avec leur professeur et
quelques notes, pour que le relevé de notes ressemble à celui d'une vraie classe. Ces matières n'ont pas de
chapitre NEORYS : leurs notes apparaissent au relevé, sans parcours de révision.

`python -m app.cli demo-matieres` (après `seed-demo` et `demo-moodle`). Rien n'est effacé ; relancer ne double rien.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.config import get_settings
from app.services import demo_moodle, plans
from app.tenancy.permissions import grant_default

TEACHERS = {  # code, nom affiché, identifiant
    "francais": ("U-PROF-FR", "Mme Haddad (fictif)", "haddad"),
    "anglais": ("U-PROF-EN", "M. Taylor (fictif)", "taylor"),
    "histoire-geographie": ("U-PROF-HG", "M. Bernard (fictif)", "bernard"),
    "physique-chimie": ("U-PROF-PC", "Mme Idrissi (fictif)", "idrissi"),
    "svt": ("U-PROF-SVT", "M. Lefèvre (fictif)", "lefevre"),
}
LABELS = {"francais": "Français", "anglais": "Anglais", "histoire-geographie": "Histoire-géographie",
          "physique-chimie": "Physique-chimie", "svt": "SVT"}
SUBJECTS = {"G-3A": ["francais", "anglais", "histoire-geographie", "physique-chimie", "svt"],
            "G-6A": ["francais", "anglais", "histoire-geographie", "svt"]}
TESTS = {  # deux évaluations par matière
    "francais": ["Dictée n°1", "Rédaction — le portrait"],
    "anglais": ["Vocabulary test", "Oral — présentation"],
    "histoire-geographie": ["Contrôle — la Première Guerre mondiale", "Croquis — les espaces productifs"],
    "physique-chimie": ["Contrôle — l'atome", "TP — circuits électriques"],
    "svt": ["Contrôle — la génétique", "Exposé — la biodiversité"],
}
SCORES = {  # élève -> notes, dans l'ordre des matières puis des évaluations
    "ines": [11, 8.5, 14, 13, 12.5, 9, 10, 15, 13.5, 16],
    "tom": [9, 12, 10.5, 11, 8, 13, 12, 9.5, 11, 10],
    "sami": [15, 16.5, 17, 15, 14, 16, 15.5, 17, 14.5, 18],
    "lea": [13, 12, 15, 14, 12, 13.5, 16, 15],
}


def add(db: Session) -> list[str]:
    s = get_settings()
    platform = demo_moodle.platform(db)
    if platform is None:
        raise LookupError("Moodle de démonstration absent : lancez d'abord `demo-moodle`.")
    pwd = hash_password(s.demo_password)
    out = []
    start = datetime.now(UTC) - timedelta(days=40)
    for gcode, subjects in SUBJECTS.items():
        grp = db.scalar(select(m.Group).where(m.Group.code == gcode))
        if grp is None:
            raise LookupError(f"Classe « {gcode} » introuvable : lancez d'abord `seed-demo`.")
        students = list(db.scalars(select(m.User).join(m.GroupMember, m.GroupMember.user_id == m.User.id)
                                   .where(m.GroupMember.group_id == grp.id, m.User.role == "student")))
        for i, subject in enumerate(subjects):
            ucode, name, username = TEACHERS[subject]
            prof = db.scalar(select(m.User).where(m.User.code == ucode))
            if prof is None:
                prof = m.User(code=ucode, institution_id=grp.institution_id, role="teacher", display_name=name,
                              username=username, password_hash=pwd)
                db.add(prof)
                db.flush()
                grant_default(db, prof)
            ccode = f"CRS-{subject.upper()[:6]}-{gcode[2:]}"
            crs = db.scalar(select(m.Course).where(m.Course.code == ccode))
            if crs is None:
                crs = m.Course(code=ccode, institution_id=grp.institution_id, discipline=subject,
                               label=f"{LABELS[subject]} — {grp.label.split(' (')[0]}", group_id=grp.id,
                               teacher_id=prof.id)
                db.add(crs)
                db.flush()
                db.add(m.CourseTeacher(course_id=crs.id, user_id=prof.id, role="main"))
                plans.ensure_plan(db, crs)
                out.append(f"{crs.label} : {name} ({username})")
            for j, title in enumerate(TESTS[subject]):
                ext = f"demo-{ccode}-{j + 1}"
                item = db.scalar(select(m.GradeItem).where(m.GradeItem.platform_id == platform.id,
                                                           m.GradeItem.external_id == ext))
                if item is None:
                    item = m.GradeItem(platform_id=platform.id, course_id=crs.id, external_id=ext, name=title,
                                       competencies=[], competencies_source="teacher")
                    db.add(item)
                    db.flush()
                when = start + timedelta(days=7 * i + 14 * j)
                for st in students:
                    scores = SCORES.get(st.username or "")
                    k = 2 * i + j
                    if not scores or k >= len(scores):
                        continue
                    have = db.scalar(select(m.GradeRecord).where(m.GradeRecord.item_id == item.id,
                                                                 m.GradeRecord.student_id == st.id))
                    if have is None:
                        db.add(m.GradeRecord(item_id=item.id, student_id=st.id, score=scores[k], raw=str(scores[k]),
                                             graded_at=when, message_sent_at=when))
    db.flush()
    out.append(f"Matières et notes de démonstration en place. Mot de passe des professeurs : {s.demo_password}")
    return out
