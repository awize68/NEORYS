"""Démo de l'espace parent (lot VC1) : les parents d'Inès, de Tom et de Sami, sans rien effacer.

`python -m app.cli demo-parents` (après `demo-moodle` pour avoir des notes). Mot de passe : celui de la démo.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.config import get_settings
from app.services import guardians as gd
from app.services import moodle
from app.services import notifications as nt

PARENTS = [  # élève, nom du parent, lien, e-mail (identifiant), téléphone, consentement déjà donné
    ("ines", "Samira Benali", "mother", "samira.benali@exemple.ma", "+212 600 000 001", True),
    ("ines", "Karim Benali", "father", "karim.benali@exemple.ma", "+212 600 000 002", False),
    ("tom", "Julie Martin", "mother", "julie.martin@exemple.fr", "+33 6 00 00 00 03", True),
    ("sami", "Youssef Alaoui", "father", "youssef.alaoui@exemple.ma", "+212 600 000 004", True),
]


def add(db: Session) -> list[str]:
    s = get_settings()
    out = []
    pwd = hash_password(s.demo_password)
    for username, name, relation, email, phone, consent in PARENTS:
        student = db.scalar(select(m.User).where(m.User.username == username, m.User.role == "student"))
        if student is None:
            raise LookupError(f"Élève « {username} » introuvable : lancez d'abord `seed-demo`.")
        inst = db.get(m.Institution, student.institution_id)
        res = gd.link_guardian(db, inst, student, display_name=name, email=email, phone=phone, relation=relation,
                               send_email=False)
        res.parent.password_hash = pwd
        if consent:
            gd.give_consent(db, res.parent, student.id)
        # Notes déjà lues (Moodle simulé) : le parent les retrouve dans ses notifications.
        have = {str((n.params or {}).get("record")) for n in nt.for_user(db, res.parent, limit=500)}
        scale = moodle.scale_of(db, student.institution_id)
        for rec, item in db.execute(select(m.GradeRecord, m.GradeItem)
                                    .join(m.GradeItem, m.GradeItem.id == m.GradeRecord.item_id)
                                    .where(m.GradeRecord.student_id == student.id)).tuples():
            if str(rec.id) in have:
                continue
            crs = db.get(m.Course, item.course_id)
            nt.notify(db, res.parent, "grade.published",
                      {"name": item.name, "course": crs.label, "score": rec.score, "max": scale.max,
                       "below": rec.score < scale.pass_mark, "student": student.display_name, "record": str(rec.id)},
                      link=f"/famille/enfants/{student.id}", student=student)
        out.append(f"{name} ({email}) → {student.display_name}" + ("" if consent else " — consentement à donner"))
    db.flush()
    out.append(f"Mot de passe des comptes parents : {s.demo_password}")
    return out
