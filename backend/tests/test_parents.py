"""Espace Vie de classe, lot VC1 : comptes parents, consentement, notes vues par les familles, notifications."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.services import demo_moodle, demo_parents, guardians, notifications
from app.tenancy import settings as st


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")  # notes : Inès 7 et 12, Tom 9 et 11, Sami 13,5 et 15
        demo_parents.add(db)
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def student_id(client, admin, username):
    users = client.get("/api/administration", headers=admin).json()["users"]
    return next(u["id"] for u in users if u["username"] == username)


def test_parent_sees_grades_and_remediation_progress(client):
    h = login(client, "samira.benali@exemple.ma")
    me = client.get("/api/auth/me", headers=h).json()
    assert me["role"] == "parent" and me["courses"] == []
    kids = client.get("/api/parent/children", headers=h).json()["children"]
    assert [k["display_name"] for k in kids] == ["Inès (élève A)"] and kids[0]["consent"]
    child = client.get(f"/api/parent/children/{kids[0]['id']}", headers=h).json()
    # Moyenne de la classe : désactivée par défaut.
    assert child["max"] == 20 and child["pass_mark"] == 10 and not child["class_average"]
    low = next(g for g in child["grades"] if g["score"] == 7)
    assert low["below"] and low["class_average"] is None
    assert low["remediation"] == {"done": False, "started": False, "progress": low["remediation"]["progress"]}
    assert low["remediation"]["progress"]["total"] > 0
    # Le parent qui regarde ne marque pas le parcours comme commencé par l'enfant.
    again = client.get(f"/api/parent/children/{kids[0]['id']}", headers=h).json()
    assert next(g for g in again["grades"] if g["score"] == 7)["remediation"]["started"] is False


def test_class_average_when_the_school_turns_it_on(client):
    h, admin = login(client, "samira.benali@exemple.ma"), login(client, "admin")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]["id"]
    url = "/api/administration/settings/grades.class_average"
    assert client.put(url, json={"value": True}, headers=h).status_code == 403
    assert client.put("/api/administration/settings/grades.show_rank", json={"value": True},
                      headers=admin).status_code == 404  # hors de la liste des réglages modifiables ici
    assert client.put(url, json={"value": True}, headers=admin).status_code == 200
    try:
        child = client.get(f"/api/parent/children/{kid}", headers=h).json()
        low = next(g for g in child["grades"] if g["score"] == 7)
        assert child["class_average"] and low["class_average"] == round((7 + 9 + 13.5) / 3, 1)
        # Le relevé de notes, lui, n'affiche jamais de moyenne.
        rep = client.get(f"/api/parent/children/{kid}/report", headers=h).json()
        assert all("class_average" not in g for s in rep["subjects"] for g in s["grades"])
    finally:
        client.put(url, json={"value": False}, headers=admin)


def test_nothing_is_shown_before_consent(client):
    h = login(client, "karim.benali@exemple.ma")
    kid = client.get("/api/parent/children", headers=h).json()["children"][0]
    assert kid["consent"] is False
    before = client.get(f"/api/parent/children/{kid['id']}", headers=h).json()
    assert before["grades"] == [] and before["consent"] is False
    assert client.post(f"/api/parent/children/{kid['id']}/consent", headers=h).status_code == 200
    after = client.get(f"/api/parent/children/{kid['id']}", headers=h).json()
    assert after["consent"] and len(after["grades"]) == 2


def test_parent_only_sees_own_children_and_students_cannot_use_the_parent_space(client):
    h = login(client, "julie.martin@exemple.fr")
    admin = login(client, "admin")
    other = student_id(client, admin, "ines")
    assert client.get(f"/api/parent/children/{other}", headers=h).status_code == 404
    assert client.get("/api/parent/children", headers=login(client, "ines")).status_code == 403
    # Un parent n'a aucun droit d'administration.
    assert client.get("/api/administration", headers=h).status_code == 403


def test_admin_links_parents_with_mandatory_email_and_phone(client):
    admin = login(client, "admin")
    sami, tom = student_id(client, admin, "sami"), student_id(client, admin, "tom")
    bad = client.post(f"/api/administration/students/{sami}/guardians", headers=admin,
                      json={"display_name": "Nadia", "email": "pas-un-email", "phone": "0600000000"})
    assert bad.status_code == 422
    no_phone = client.post(f"/api/administration/students/{sami}/guardians", headers=admin,
                           json={"display_name": "Nadia", "email": "nadia@exemple.ma", "phone": "12"})
    assert no_phone.status_code == 422
    r = client.post(f"/api/administration/students/{sami}/guardians", headers=admin,
                    json={"display_name": "Nadia Alaoui", "email": "Nadia@Exemple.ma", "phone": "06 00 00 00 05",
                          "relation": "mother"}).json()
    cred = r["credential"]
    assert cred["username"] == "nadia@exemple.ma" and len(cred["code"]) == 6 and cred["role"] == "parent"
    assert r["emailed"] is False  # pas de SMTP dans les tests : le code est sur la carte
    assert {g["display_name"] for g in r["guardians"]} == {"Youssef Alaoui", "Nadia Alaoui"}
    # Même adresse pour un second enfant : le même compte, sans nouveau code.
    r2 = client.post(f"/api/administration/students/{tom}/guardians", headers=admin,
                     json={"display_name": "Nadia Alaoui", "email": "nadia@exemple.ma", "phone": "0600000005"}).json()
    assert r2["credential"] is None
    h = login(client, "nadia@exemple.ma", cred["code"])
    assert len(client.get("/api/parent/children", headers=h).json()["children"]) == 2
    # Le parent choisit son mot de passe.
    short = client.post("/api/auth/me/password", headers=h, json={"current": cred["code"], "new": "court"})
    assert short.status_code == 422
    assert client.post("/api/auth/me/password", headers=h,
                       json={"current": cred["code"], "new": "un-vrai-mot-de-passe"}).status_code == 200
    login(client, "nadia@exemple.ma", "un-vrai-mot-de-passe")
    link = next(g for g in r2["guardians"] if g["display_name"] == "Nadia Alaoui")
    assert client.delete(f"/api/administration/guardians/{link['id']}", headers=admin).status_code == 200
    assert len(client.get("/api/parent/children", headers=h).json()["children"]) == 1
    # Un enseignant ne gère pas les parents.
    assert client.get(f"/api/administration/students/{sami}/guardians",
                      headers=login(client, "martin")).status_code == 403


def test_csv_import_creates_parent_accounts(client):
    admin = login(client, "admin")
    csv = ("Nom;Prénom;Classe;Parent 1;Email parent 1;Téléphone parent 1;Parent 2;E-mail parent 2;Tel parent 2\n"
           "Haddad;Lina;3e A;Fatima Haddad;fatima.haddad@exemple.ma;+212 611 111 111;;;\n"
           "Rami;Adam;3e A;Omar Rami;omar.rami@;0612;Leila Rami;leila.rami@exemple.ma;0622222222\n")
    p = client.post("/api/administration/import/preview", headers=admin, json={"content": csv}).json()
    assert p["mapping"]["parent1_email"] == 4 and p["mapping"]["parent2_phone"] == 8
    assert p["guardians"] == 2 and len(p["errors"]) == 1 and "Ligne 3, parent 1" in p["errors"][0]
    r = client.post("/api/administration/import", headers=admin, json={"content": csv}).json()
    roles = sorted(c["role"] for c in r["created"])
    assert roles == ["parent", "parent", "student", "student"] and r["guardians"] == 2
    fatima = next(c for c in r["created"] if c["username"] == "fatima.haddad@exemple.ma")
    assert fatima["group"].startswith("Lina Haddad")


def test_new_grade_notifies_student_and_parents_in_their_language(client, db):
    ines = db.scalar(select(m.User).where(m.User.username == "ines"))
    rec, item = db.execute(select(m.GradeRecord, m.GradeItem).join(m.GradeItem)
                           .where(m.GradeRecord.student_id == ines.id, m.GradeRecord.score == 7)).one()
    crs = db.get(m.Course, item.course_id)
    n = notifications.grade_published(db, rec, item, crs, 10, 20)
    assert n == 3  # Inès, sa mère, son père
    db.commit()
    h = login(client, "samira.benali@exemple.ma")
    fr = client.get("/api/notifications", headers=h).json()
    top = fr["items"][0]
    assert fr["unread"] >= 1 and top["title"].startswith("Nouvelle note")
    assert "Inès (élève A) a obtenu 7/20" in top["body"] and "parcours de révision" in top["body"]
    ar = client.get("/api/notifications", headers={**h, "Accept-Language": "ar"}).json()["items"][0]
    assert ar["title"].startswith("نقطة جديدة")
    assert client.post(f"/api/notifications/{top['id']}/read", headers=h).json()["unread"] == fr["unread"] - 1
    student = client.get("/api/notifications", headers=login(client, "ines")).json()["items"][0]
    assert student["body"].startswith("Tu as obtenu 7/20") and student["link"].startswith("/moi/notes/")


def test_quiet_hours_and_rest_days(db):
    inst = db.scalar(select(m.Institution).limit(1))
    inst.timezone = "Europe/Paris"  # UTC+1 en hiver
    st.put(db, "institution", str(inst.id), "notifications.quiet_hours", ["20:00", "07:00"])
    st.put(db, "institution", str(inst.id), "notifications.rest_days", [])
    at = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    assert notifications.next_delivery(db, inst.id, at(2026, 12, 16, 10)) == at(2026, 12, 16, 10)
    assert notifications.next_delivery(db, inst.id, at(2026, 12, 16, 20)) == at(2026, 12, 17, 6)   # 21 h → 7 h
    assert notifications.next_delivery(db, inst.id, at(2026, 12, 17, 2)) == at(2026, 12, 17, 6)    # 3 h → 7 h
    st.put(db, "institution", str(inst.id), "notifications.rest_days", [5])  # vendredi
    # Jeudi 21 h : vendredi est un jour de repos, l'e-mail part samedi à 7 h.
    assert notifications.next_delivery(db, inst.id, at(2026, 12, 17, 20)) == at(2026, 12, 19, 6)


def test_emails_are_sent_in_the_reader_language_and_respect_preferences(client, db):
    parent = db.scalar(select(m.User).where(m.User.username == "youssef.alaoui@exemple.ma"))
    sami = db.scalar(select(m.User).where(m.User.username == "sami"))
    parent.locale = "ar"
    past = datetime(2026, 1, 5, 10, tzinfo=UTC)
    n1 = notifications.notify(db, parent, "grade.published",
                              {"name": "Contrôle 3", "course": "Maths", "score": 8, "max": 20, "below": True,
                               "student": "Sami", "record": "x"}, link="/famille", student=sami, now=past)
    notifications.set_pref(db, parent, "remediation.done", False)
    n2 = notifications.notify(db, parent, "remediation.done", {"name": "Contrôle 3", "student": "Sami"},
                              student=sami, now=past)
    assert n1.email_status == "pending" and n2.email_status == "none"  # e-mail coupé par le parent
    sent = []
    r = notifications.send_pending(db, datetime.now(UTC), sender=sent.append)
    assert r["sent"] >= 1 and n1.email_status == "sent"
    mail = next(x for x in sent if x["To"] == "youssef.alaoui@exemple.ma")
    assert "نقطة جديدة" in mail["Subject"] and "Sami" in mail.get_content()
    # Sans SMTP configuré, rien ne part : l'e-mail est marqué non envoyé, la notification reste visible.
    n3 = notifications.notify(db, parent, "grade.published", n1.params, student=sami, now=past)
    notifications.send_pending(db, datetime.now(UTC))
    assert n3.email_status == "skipped" and n3.email_error == "SMTP non configuré"
    db.rollback()


def test_guardian_tables_are_isolated_by_institution():
    from app.tenancy.rls import RLS_TABLES

    assert RLS_TABLES["guardianship"] == "institution_id" and RLS_TABLES["notification"] == "institution_id"
    assert guardians.clean_phone("٠٦١٢٣٤٥٦٧٨") == "0612345678"
    assert guardians.clean_phone("00212 6 12 34 56 78") == "+212612345678"
