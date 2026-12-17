"""Initialisation de la base de démonstration : pack + établissement + traces + recalcul.

Une seule commande (scénario de démo, « Préparation ») : `python -m app.cli reset-demo`.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import models as m
from app.auth.security import hash_password
from app.config import get_settings
from app.packs.loader import LoadReport, load_pack, pack_from_db
from app.services import plans, xapi
from app.services.demo_data import read_demo
from app.services.pipeline import recompute_student
from app.tenancy import refs
from app.tenancy import settings as st
from app.tenancy.permissions import grant_default


def username_for(display_name: str) -> str:
    """« Mme Martin (fictif) » -> martin ; « Inès (élève A) » -> ines ; « Admin démo » -> admin."""
    name = re.sub(r"\(.*?\)", "", display_name)
    name = re.sub(r"^(Mme|M\.|Mr|Mlle)\s+", "", name.strip())
    first = name.split()[0] if name.split() else display_name
    return unicodedata.normalize("NFKD", first).encode("ascii", "ignore").decode().lower()


def truncate_all(db: Session) -> None:
    tables = ", ".join(f'"{t.name}"' for t in m.Base.metadata.sorted_tables)
    db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def _dt(v) -> datetime:
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def seed_demo(db: Session, data_dir: Path | None = None, password: str | None = None) -> LoadReport:
    s = get_settings()
    data_dir = Path(data_dir or s.data_dir)
    password = password or s.demo_password
    demo = read_demo(data_dir / "demo")
    inst_data = demo.institution

    report = None
    for pack_code in {p for c in inst_data["courses"] for p in c.get("packs", [])} or {s.default_pack}:
        report = load_pack(db, data_dir / "packs" / pack_code)

    i = inst_data["institution"]
    country = i.get("country", "FR").upper()
    if db.get(m.Country, country) is None:
        db.add(m.Country(code=country, name=i.get("country_name", country), default_locale=i.get("locale", "fr")))
    o = inst_data.get("organization") or {"id": "ORG-DEMO", "name": "Réseau de démonstration NEORYS"}
    org = m.Organization(code=o["id"], name=o["name"], kind=o.get("kind", "network"), country_code=country)
    db.add(org)
    db.flush()
    inst = m.Institution(code=i["id"], name=i["name"], type=i.get("type", "school"), country=country,
                         organization_id=org.id)
    db.add(inst)
    db.flush()
    for key, value in (i.get("settings") or {}).items():
        st.put(db, "institution", str(inst.id), key, value)
    y = inst_data.get("school_year") or {"id": "CURRENT", "label": "Année en cours"}
    year = m.SchoolYear(institution_id=inst.id, code=y["id"], label=y["label"], starts_on=y.get("starts_on"),
                        ends_on=y.get("ends_on"), periods=y.get("periods"), status="active")
    db.add(year)
    db.flush()

    pseudonyms = {x["id"]: x.get("pseudonym") for x in demo.events.get("students", [])}
    users: dict[str, m.User] = {}
    pwd_hash = hash_password(password)
    for u in inst_data["users"]:
        users[u["id"]] = m.User(code=u["id"], institution_id=inst.id, role=u["role"], display_name=u["display_name"],
                                pseudonym=pseudonyms.get(u["id"]), username=username_for(u["display_name"]),
                                password_hash=pwd_hash)
        db.add(users[u["id"]])
    db.flush()
    for user in users.values():
        grant_default(db, user)

    groups = {}
    for g in inst_data["groups"]:
        grp = m.Group(code=g["id"], institution_id=inst.id, label=g["label"], teacher_id=users[g["teacher"]].id,
                      school_year_id=year.id, level=g.get("level"))
        db.add(grp)
        db.flush()
        for sid in g["students"]:
            db.add(m.GroupMember(group_id=grp.id, user_id=users[sid].id))
        groups[g["id"]] = grp

    courses = {}
    for c in inst_data["courses"]:
        crs = m.Course(code=c["id"], institution_id=inst.id, discipline=c["discipline"], label=c["label"],
                       group_id=groups[c["group"]].id, teacher_id=users[c["teacher"]].id)
        db.add(crs)
        db.flush()
        db.add(m.CourseTeacher(course_id=crs.id, user_id=crs.teacher_id, role="main"))
        for pcode in c.get("packs", []):
            p = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == pcode))
            db.add(m.CoursePack(course_id=crs.id, pack_id=p.id, pack_version=p.version, status="published"))
        db.flush()
        plans.ensure_plan(db, crs)
        courses[c["id"]] = crs

    # Les documents de démonstration passent par l'import réel (module 2) : stockage, découpage en blocs.
    from app.services.extraction import import_resource

    for r in inst_data.get("resources", []):
        path = data_dir / r["file"].removeprefix("data/")
        res = import_resource(db, courses[r["course"]], path.name, path.read_bytes(), users[r["uploaded_by"]],
                              title=r["title"]).resource
        res.code = r["id"]

    # Les traces de démonstration appartiennent au premier cours (un seul dans le PoC).
    course = next(iter(courses.values()))
    sessions = {}
    for sdef in demo.sessions:
        ls = m.LearningSession(course_id=course.id, code=sdef["id"], label=sdef["label"],
                               date=sdef["date"] if isinstance(sdef["date"], date)
                               else date.fromisoformat(sdef["date"]))
        db.add(ls)
        sessions[sdef["id"]] = ls
    db.flush()

    pack_code = db.get(m.ChapterPack, db.scalar(select(m.CoursePack.pack_id).where(
        m.CoursePack.course_id == course.id))).code
    act_ids = {a.code: a.id for a in db.scalars(select(m.Activity))}
    item_ids = {db.get(m.Activity, it.activity_id).code: it.id for it in db.scalars(select(m.AssessmentItem))}
    for e in demo.raw_events():
        code = e.get("activity") or e["assessment_item"]
        nl = e.get("number_line") or {}
        mode = e.get("input_mode") or ("form" if e.get("fields") else "steps" if e.get("steps") else "final")
        db.add(m.LearningEvent(
            code=e["id"], student_id=users[e["student"]].id, course_id=course.id, session_id=sessions[e["session"]].id,
            activity_id=act_ids[code], assessment_item_id=item_ids.get(code) if e.get("assessment_item") else None,
            occurred_at=_dt(e["at"]), input_mode=mode, steps=e.get("steps"), final_answer=e.get("final_answer"),
            number_line_bound=None if not nl else str(nl["bound"]), number_line_closed=nl.get("closed"),
            number_line_side=nl.get("side"), context_answer=e.get("context_answer"), boolean_answer=e.get("boolean"),
            form_answer=e.get("fields"),
            client_meta={"source": "data/demo/learning_events.yaml",
                         **({"via_intervention": e["via_intervention"]} if e.get("via_intervention") else {})}))
    db.flush()

    apply_ent_links(db, inst_data)
    pack = pack_from_db(db, pack_code)
    for uid in demo.student_ids:
        recompute_student(db, users[uid].id, course.id, pack)
    db.flush()
    xapi.backfill(db)
    from app.services import demo_geometry

    demo_geometry.add(db)
    db.add(m.AuditLog(actor="system:seed", action="demo.reset", details={"pack": pack_code}))
    return report


def apply_ent_links(db: Session, inst_data: dict | None = None) -> int:
    """Relie l'établissement, la classe et les comptes de démonstration à l'ENT simulé (UAI, code de classe,
    identifiants opaques). Sans effet si c'est déjà fait ; utilisable sur une base existante (`ent-demo-links`)."""
    if inst_data is None:
        inst_data = read_demo(get_settings().data_dir / "demo").institution
    provider = get_settings().oidc_provider_name
    i = inst_data["institution"]
    inst = db.scalar(select(m.Institution).where(m.Institution.code == i["id"]))
    if inst is None:
        return 0
    if i.get("uai"):
        refs.set_ref(db, refs.UAI, "institution", inst.id, i["uai"])
    for g in inst_data["groups"]:
        grp = db.scalar(select(m.Group).where(m.Group.code == g["id"]))
        if grp is not None and g.get("ent_code"):
            refs.set_ref(db, refs.ENT_CLASS, "group", grp.id, g["ent_code"], scope_id=inst.id)
    n = 0
    for u in inst_data["users"]:
        user = db.scalar(select(m.User).where(m.User.code == u["id"]))
        if user is None or not u.get("ent_ido"):
            continue
        exists = db.scalar(select(m.ExternalIdentity).where(m.ExternalIdentity.provider == provider,
                                                            m.ExternalIdentity.subject == u["ent_ido"]))
        if exists is None:
            db.add(m.ExternalIdentity(provider=provider, subject=u["ent_ido"], user_id=user.id))
            n += 1
    db.flush()
    return n


def reset_demo(db: Session, data_dir: Path | None = None) -> LoadReport:
    truncate_all(db)
    report = seed_demo(db, data_dir)
    db.commit()
    return report


def is_empty(db: Session) -> bool:
    return db.scalar(select(m.User.id).limit(1)) is None
