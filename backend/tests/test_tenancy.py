"""Socle multi-pays (lot S0) : réglages en cascade, rôles sur périmètre, identifiants externes, RLS, migration."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, select, text

from app import models as m
from app.tenancy import refs
from app.tenancy import settings as st
from app.tenancy.permissions import grant, has_permission, scope_of


def _demo_inst(db) -> m.Institution:
    return db.scalar(select(m.Institution).where(m.Institution.code == "INST-DEMO"))


def _other_school(db, country="SN"):
    """Un second établissement, dans un autre pays et un sous-réseau d'une organisation régionale."""
    if db.get(m.Country, country) is None:
        db.add(m.Country(code=country, name=country, default_locale="fr"))
    region = m.Organization(code=f"ORG-REG-{uuid.uuid4().hex[:6]}", name="Région", kind="region",
                            country_code=country)
    db.add(region)
    db.flush()
    network = m.Organization(code=f"ORG-NET-{uuid.uuid4().hex[:6]}", name="Réseau", parent_id=region.id)
    db.add(network)
    db.flush()
    inst = m.Institution(code=f"INST-{uuid.uuid4().hex[:6]}", name="École", type="primary", country=country,
                         organization_id=network.id)
    db.add(inst)
    db.flush()
    db.add(m.Group(code=f"G-{uuid.uuid4().hex[:6]}", institution_id=inst.id, label="CM1 A", level="CM1"))
    db.flush()
    return region, network, inst


def test_demo_is_organised_country_organisation_school_year(db):
    inst = _demo_inst(db)
    assert inst.country == "FR" and db.get(m.Organization, inst.organization_id).code == "ORG-DEMO"
    year = db.scalar(select(m.SchoolYear).where(m.SchoolYear.institution_id == inst.id))
    g = db.scalar(select(m.Group).where(m.Group.code == "G-3A"))
    assert g.school_year_id == year.id and g.level == "3e" and year.code == "2026-2027"
    assert refs.find(db, refs.UAI, "institution", "0999999Z") == inst.id
    assert refs.find(db, refs.ENT_CLASS, "group", "3A", scope_id=inst.id) == g.id
    crs = db.scalar(select(m.Course).where(m.Course.code == "CRS-MATH-3A"))
    assert db.get(m.CourseTeacher, (crs.id, crs.teacher_id)) is not None


def test_same_class_code_in_two_schools_does_not_collide(db):
    _, _, other = _other_school(db)
    g = db.scalar(select(m.Group).where(m.Group.institution_id == other.id))
    refs.set_ref(db, refs.ENT_CLASS, "group", g.id, "3A", scope_id=other.id)
    assert refs.find(db, refs.ENT_CLASS, "group", "3A", scope_id=other.id) == g.id
    assert refs.find(db, refs.ENT_CLASS, "group", "3A", scope_id=_demo_inst(db).id) != g.id


def test_settings_cascade_and_locks(db):
    region, network, inst = _other_school(db)
    assert st.resolve(db, "locale.ui", inst.id).source == "default"
    st.put(db, "country", "SN", "locale.ui", "fr")
    st.put(db, "organization", str(network.id), "locale.ui", "wo")
    r = st.resolve(db, "locale.ui", inst.id)
    assert (r.value, r.source) == ("wo", f"organization:{network.id}")
    st.put(db, "institution", str(inst.id), "locale.ui", "en")
    assert st.resolve(db, "locale.ui", inst.id).value == "en"

    # La région verrouille le palier d'IA : ni le réseau ni l'école ne peuvent le changer.
    st.put(db, "organization", str(region.id), "ai.max_tier", 1, locked=True)
    with pytest.raises(st.SettingError, match="verrouillé"):
        st.put(db, "institution", str(inst.id), "ai.max_tier", 3)
    r = st.resolve(db, "ai.max_tier", inst.id)
    assert (r.value, r.locked_at) == (1, f"organization:{region.id}")
    # Le verrou ne touche pas les établissements d'autres organisations.
    assert st.resolve(db, "ai.max_tier", _demo_inst(db).id).value == 3
    with pytest.raises(st.SettingError, match="inconnu"):
        st.put(db, "institution", str(inst.id), "locale.uii", "fr")


def test_existing_accounts_got_scoped_roles(db):
    inst = _demo_inst(db)
    prof = db.scalar(select(m.User).where(m.User.code == "U-PROF"))
    admin = db.scalar(select(m.User).where(m.User.code == "U-ADMIN"))
    assert has_permission(db, prof, "chapter.publish", institution_id=inst.id)
    assert not has_permission(db, prof, "users.import")
    assert has_permission(db, admin, "users.import", institution_id=inst.id)
    assert scope_of(db, prof).institution_ids == {inst.id}


def test_organisation_role_covers_its_sub_networks_only(db):
    region, network, inst = _other_school(db)
    prof = db.scalar(select(m.User).where(m.User.code == "U-PROF"))
    grant(db, prof, "org_admin", "organization", str(region.id))
    assert has_permission(db, prof, "users.import", institution_id=inst.id)
    assert not has_permission(db, prof, "users.import", institution_id=_demo_inst(db).id)
    assert scope_of(db, prof).institution_ids == {inst.id, _demo_inst(db).id}
    # Un rôle posé sur une classe ne donne aucun droit sur tout l'établissement.
    g = db.scalar(select(m.Group).where(m.Group.institution_id == inst.id))
    stu = db.scalar(select(m.User).where(m.User.code == "U-S-A"))
    grant(db, stu, "teacher", "group", str(g.id))
    assert not has_permission(db, stu, "students.view", institution_id=inst.id)


def test_row_level_security_isolates_schools(db):
    _, _, other = _other_school(db)
    demo = _demo_inst(db)
    db.execute(text("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'neorys_rls_probe') "
                    "THEN CREATE ROLE neorys_rls_probe NOLOGIN; END IF; END $$"))
    db.execute(text("GRANT USAGE ON SCHEMA public TO neorys_rls_probe"))
    db.execute(text("GRANT SELECT ON student_group, institution TO neorys_rls_probe"))
    db.execute(text("SET LOCAL ROLE neorys_rls_probe"))

    def visible(scope: str) -> set[uuid.UUID]:
        db.execute(text("SELECT set_config('neorys.scope', :s, true)"), {"s": scope})
        return set(db.scalars(text("SELECT institution_id FROM student_group")))

    assert visible(str(demo.id)) == {demo.id}
    assert visible(f"{demo.id},{other.id}") == {demo.id, other.id}
    assert visible("*") >= {demo.id, other.id}
    assert visible("") == set()  # sans périmètre : rien
    db.execute(text("SELECT set_config('neorys.scope', :s, true)"), {"s": str(other.id)})
    assert db.scalar(text("SELECT count(*) FROM institution")) == 1


def test_api_requests_still_work_with_the_scope_set(seeded_db):
    """`current_user` pose le périmètre RLS du compte ; les écrans de l'enseignant fonctionnent toujours."""
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"username": "martin", "password": "demo"}).json()["access_token"]
    r = client.get("/api/courses/CRS-MATH-3A/dashboard", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and r.json()


# --------------------------------------------------------------------------- migration 0011 sur des données
def test_migration_0011_moves_existing_data(migrated_db):
    from pathlib import Path

    from alembic.config import Config

    from alembic import command

    url = migrated_db.rsplit("/", 1)[0] + "/neorys_test_migration"
    admin = create_engine(migrated_db, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS neorys_test_migration"))
        c.execute(text("CREATE DATABASE neorys_test_migration"))
    try:
        root = Path(__file__).resolve().parents[1]
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "alembic"))
        cfg.attributes["database_url"] = url
        command.upgrade(cfg, "0010")
        eng = create_engine(url)
        i, g, u, a, c_ = (uuid.uuid4() for _ in range(5))
        with eng.begin() as c:
            c.execute(text("INSERT INTO institution (id, code, name, type, country, uai, settings) VALUES "
                           "(:i, 'I1', 'Collège', 'college', 'fr', '0123456A', '{\"x\": 1}')"), {"i": i})
            c.execute(text("INSERT INTO app_user (id, institution_id, role, display_name, username, password_hash) "
                           "VALUES (:u, :i, 'teacher', 'Prof', 'p', '!'), (:a, NULL, 'admin', 'Admin', 'a', '!')"),
                      {"u": u, "a": a, "i": i})
            c.execute(text("INSERT INTO student_group (id, code, institution_id, label, ent_code) "
                           "VALUES (:g, 'G1', :i, '3e A', '3A')"), {"g": g, "i": i})
            c.execute(text("INSERT INTO course (id, code, institution_id, discipline, label, group_id, teacher_id) "
                           "VALUES (:c, 'C1', :i, 'maths', 'Maths', :g, :u)"), {"c": c_, "i": i, "g": g, "u": u})
        command.upgrade(cfg, "0011")
        with eng.connect() as c:
            c.execute(text("SELECT set_config('neorys.scope', '*', false)"))
            assert c.scalar(text("SELECT country FROM institution")) == "FR"
            assert c.scalar(text("SELECT value FROM external_ref WHERE system = 'uai'")) == "0123456A"
            assert c.scalar(text("SELECT value FROM external_ref WHERE system = 'ent:div'")) == "3A"
            assert c.scalar(text("SELECT count(*) FROM school_year")) == 1
            assert c.scalar(text("SELECT school_year_id IS NOT NULL FROM student_group"))
            assert c.scalar(text("SELECT value FROM setting WHERE key = 'x'")) == 1
            roles = dict(c.execute(text("SELECT role, scope_type FROM role_assignment")).all())
            assert roles == {"teacher": "institution", "platform_admin": "platform"}
            assert c.scalar(text("SELECT count(*) FROM course_teacher")) == 1
        command.downgrade(cfg, "0010")
        with eng.connect() as c:
            assert c.scalar(text("SELECT uai FROM institution")) == "0123456A"
            assert c.scalar(text("SELECT ent_code FROM student_group")) == "3A"
        eng.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text("DROP DATABASE IF EXISTS neorys_test_migration WITH (FORCE)"))
        admin.dispose()



# --------------------------------------------------------------------------- compte applicatif (RLS active)
def test_app_role_is_subject_to_rls_and_the_api_still_works(seeded_db):
    """L'application tourne avec un compte dédié : la RLS s'applique et les écrans fonctionnent."""
    from fastapi.testclient import TestClient
    from sqlalchemy.engine import make_url

    from app.db import get_db
    from app.main import app
    from app.tenancy.dbrole import ensure_app_role, role_status

    app_url = make_url(seeded_db).set(username="neorys_app_test", password="test-app-pw") \
        .render_as_string(hide_password=False)
    assert "créé" in ensure_app_role(seeded_db, app_url) or "mis à jour" in ensure_app_role(seeded_db, app_url)
    st_ = role_status(app_url)
    assert st_.rls_active and not st_.superuser

    from sqlalchemy.orm import sessionmaker

    eng = create_engine(app_url)
    factory = sessionmaker(bind=eng, expire_on_commit=False)

    def app_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = app_db
    try:
        client = TestClient(app)
        for user, path in (("martin", "/api/courses/CRS-MATH-3A/dashboard"), ("ines", "/api/auth/me")):
            tok = client.post("/api/auth/login", json={"username": user, "password": "demo"}).json()["access_token"]
            r = client.get(path, headers={"Authorization": f"Bearer {tok}"})
            assert r.status_code == 200, (user, r.text)
        # Sans périmètre posé, le compte applicatif ne voit aucune classe.
        with eng.connect() as c:
            c.execute(text("SELECT set_config('neorys.scope', '', false)"))
            assert c.scalar(text("SELECT count(*) FROM student_group")) == 0
    finally:
        app.dependency_overrides.pop(get_db, None)
        eng.dispose()
