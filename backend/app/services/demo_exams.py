"""Démo de « Préparer le Brevet / le Bac » : le pack France pour le pays de l'établissement de démonstration, une
classe de 3e avec un élève (noah), et deux sujets d'entraînement FICTIFS rédigés par NEORYS : le sujet A est
publié, le sujet B est préparé et attend la relecture d'un enseignant.

Ajout sans rien effacer (CLI `demo-annales`). L'accompagnement des deux sujets est rejoué depuis
data/llm_recordings (aucun appel au réseau).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.config import get_settings
from app.country_packs import service as cps
from app.country_packs.loader import get_pack
from app.llm.provider import LlmService, OfflineProvider
from app.services import exams as xs
from app.tenancy.permissions import grant_default

GROUP, STUDENT = "G-3B", "U-S-3B"
TRIANGLE = {
    "board": {"bbox": [-1.5, 7.5, 9.5, -1.5], "grid": False, "axis": False},
    "given": [{"id": "A", "kind": "point", "at": [0, 0]}, {"id": "B", "kind": "point", "at": [0, 6]},
              {"id": "C", "kind": "point", "at": [8, 0]}, {"id": "M", "kind": "point", "at": [2, 4.5]},
              {"id": "N", "kind": "point", "at": [0, 4.5]},
              {"id": "t", "kind": "polygon", "through": ["A", "B", "C"]},
              {"id": "mn", "kind": "segment", "through": ["M", "N"]}],
    "tools": [],
}
PAPERS = [("brevet-maths-entrainement-a.md", 2026, "Sujet d'entraînement A", True),
          ("brevet-maths-entrainement-b.md", 2026, "Sujet d'entraînement B", False)]


def add(db: Session) -> list[str]:
    s = get_settings()
    inst = db.scalar(select(m.Institution).where(m.Institution.code == "INST-DEMO"))
    if inst is None:
        raise LookupError("Établissement de démonstration absent : lancez d'abord reset-demo.")
    out: list[str] = []
    country = db.get(m.Country, inst.country)
    if not country.pack_code:
        cps.assign(db, country.code, "fr")
        out.append(f"pack pays France attribué au pays {country.code}")
    pack = get_pack(country.pack_code)
    teacher = db.scalar(select(m.User).where(m.User.role == "teacher", m.User.institution_id == inst.id)
                        .order_by(m.User.username))
    manager = db.scalar(select(m.User).where(m.User.role == "admin", m.User.institution_id == inst.id)
                        .order_by(m.User.username)) or teacher  # le Responsable gère les annales
    student = db.scalar(select(m.User).where(m.User.code == STUDENT))
    if student is None:
        student = m.User(code=STUDENT, institution_id=inst.id, role="student", display_name="Noah (élève 3e)",
                         username="noah", password_hash=hash_password(s.demo_password))
        db.add(student)
        db.flush()
        grant_default(db, student)
        out.append("élève « noah » créé (mot de passe de démonstration)")
    if db.scalar(select(m.Group).where(m.Group.code == GROUP)) is None:
        year = db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id))
        group = m.Group(code=GROUP, institution_id=inst.id, label="3e B (démo)", teacher_id=teacher.id if teacher
                        else None, school_year_id=year.id if year else None, level="3e")
        db.add(group)
        db.flush()
        db.add(m.GroupMember(group_id=group.id, user_id=student.id))
        out.append("classe 3e B créée")
    svc = LlmService(OfflineProvider(s.llm_recordings_dir), db)
    for name, year, session, publish in PAPERS:
        data = (s.data_dir / "exams" / "fr" / name).read_bytes()
        try:
            paper = xs.import_paper(db, manager, pack, exam="brevet", subject="mathematiques", year=year,
                                    source="neorys", filename=name, data=data, session=session)
        except xs.ExamError as exc:
            if exc.code != "exams.duplicate":
                raise
            if publish:  # démo déjà en place : on ajoute la figure si elle manque (version antérieure)
                import hashlib

                sha = hashlib.sha256(data).hexdigest()
                paper = db.scalar(select(m.ExamPaper).where(m.ExamPaper.sha256 == sha))
                added = 0
                for q in xs.questions_of(db, paper) if paper else []:
                    if q.number.startswith("2.") and not (q.prep or {}).get("figure"):
                        q.prep = dict(q.prep, figure=TRIANGLE)
                        added += 1
                if added:
                    out.append(f"figure ajoutée à l'exercice 2 du sujet « {paper.title} »")
            continue
        xs.prepare(db, paper, svc, _embedder())
        for q in xs.questions_of(db, paper):  # figure de l'exercice 2, ajoutée à la relecture
            if q.number.startswith("2.") and publish:
                q.prep = dict(q.prep, figure=TRIANGLE)
        if publish:
            for q in xs.questions_of(db, paper):
                xs.validate_question(q, manager)
            xs.publish(db, paper, manager, _embedder())
        out.append(f"sujet « {paper.title} » " + ("publié" if publish else "préparé, à relire"))
    db.flush()
    return out or ["déjà en place"]


def _embedder():
    from app.ai.embeddings import get_embedder

    try:
        return get_embedder()
    except LookupError:
        return None
