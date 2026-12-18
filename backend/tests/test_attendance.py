"""Absences et retards : appel du professeur, parents prévenus (une seule fois, correction annoncée), SMS,
justification par le parent, décision de la vie scolaire, droits et cloisonnement."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.services import attendance as att
from app.services import demo_attendance, demo_parents, sms

COURSE = "CRS-MATH-3A"


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    with session_factory(seeded_db)() as db:
        demo_parents.add(db)
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username, password="demo"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def ids(client, h, day, slot="08:00"):
    sheet = client.get(f"/api/attendance/courses/{COURSE}", params={"day": day, "slot": slot}, headers=h).json()
    return {s["display_name"].split(" ")[0]: s["id"] for s in sheet["students"]}, sheet


def notes(client, h, kind):
    return [n for n in client.get("/api/notifications", headers=h).json()["items"] if n["kind"] == kind]


def test_call_notifies_parents_once_and_announces_corrections(client):
    t = login(client, "martin")
    courses = client.get("/api/attendance/courses", headers=t).json()["courses"]
    assert [c["code"] for c in courses] == [COURSE]
    day = date.today().isoformat()
    who, sheet = ids(client, t, day)
    assert not sheet["taken"] and all(s["status"] == "present" for s in sheet["students"])
    body = {"day": day, "slot": "08:00", "entries": [{"student_id": who["Inès"], "status": "absent"},
                                                     {"student_id": who["Tom"], "status": "late", "late_minutes": 12}]}
    r = client.put(f"/api/attendance/courses/{COURSE}", json=body, headers=t)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["taken"] and out["report"]["absent"] == 1 and out["report"]["late"] == 1
    assert out["report"]["notified"] == 3  # les deux parents d'Inès, la mère de Tom

    mum, dad, julie = (login(client, u) for u in ("samira.benali@exemple.ma", "karim.benali@exemple.ma",
                                                  "julie.martin@exemple.fr"))
    absent = notes(client, mum, "attendance.absent")
    assert len(absent) == 1 and "Inès" in absent[0]["title"] and "08:00" in absent[0]["body"]
    assert absent[0]["link"].startswith("/vie-scolaire?enfant=")
    assert len(notes(client, dad, "attendance.absent")) == 1  # prévenu même sans avoir encore donné son accord
    late = notes(client, julie, "attendance.late")
    assert len(late) == 1 and "12 min" in late[0]["body"]
    en = client.get("/api/notifications", headers={**julie, "Accept-Language": "en"}).json()["items"]
    assert any(n["title"].startswith("Late: Tom") for n in en)

    # Même appel enregistré une deuxième fois : personne n'est prévenu deux fois.
    assert client.put(f"/api/attendance/courses/{COURSE}", json=body, headers=t).json()["report"]["notified"] == 0
    assert len(notes(client, mum, "attendance.absent")) == 1
    # Erreur d'appel : Inès était là. Ses parents reçoivent l'annulation.
    body["entries"] = body["entries"][1:]
    assert client.put(f"/api/attendance/courses/{COURSE}", json=body, headers=t).json()["report"]["notified"] == 2
    corrected = notes(client, mum, "attendance.corrected")
    assert len(corrected) == 1 and "présent" in corrected[0]["body"]


def test_teacher_limits(client):
    t = login(client, "martin")
    who, _ = ids(client, t, date.today().isoformat())
    future = (date.today() + timedelta(days=2)).isoformat()
    r = client.put(f"/api/attendance/courses/{COURSE}", json={"day": future, "slot": "08:00", "entries": []}, headers=t)
    assert r.status_code == 400
    old = (date.today() - timedelta(days=20)).isoformat()
    r = client.put(f"/api/attendance/courses/{COURSE}", json={"day": old, "slot": "08:00", "entries": []}, headers=t)
    assert r.status_code == 403
    admin = login(client, "admin")
    assert client.put(f"/api/attendance/courses/{COURSE}", json={"day": old, "slot": "08:00", "entries": []},
                      headers=admin).status_code == 200
    durand = login(client, "durand")
    assert client.get(f"/api/attendance/courses/{COURSE}", params={"day": old, "slot": "08:00"},
                      headers=durand).status_code == 403
    r = client.put(f"/api/attendance/courses/{COURSE}", json={"day": date.today().isoformat(), "slot": "25:00",
                                                               "entries": []}, headers=t)
    assert r.status_code == 400
    lea = login(client, "lea")
    assert client.get("/api/attendance/courses", headers=lea).status_code == 403
    bad = {"day": date.today().isoformat(), "slot": "09:00",
           "entries": [{"student_id": who["Inès"], "status": "sleeping"}]}
    assert client.put(f"/api/attendance/courses/{COURSE}", json=bad, headers=t).status_code == 400


def test_parent_justifies_and_office_decides(client):
    t = login(client, "martin")
    day = (date.today() - timedelta(days=1)).isoformat()
    who, _ = ids(client, t, day, "10:00")
    client.put(f"/api/attendance/courses/{COURSE}", headers=t, json={
        "day": day, "slot": "10:00", "entries": [{"student_id": who["Inès"], "status": "absent"}]})
    mum = login(client, "samira.benali@exemple.ma")
    kid = who["Inès"]
    h = client.get(f"/api/attendance/children/{kid}", headers=mum).json()
    item = next(i for i in h["items"] if i["day"] == day and i["slot"] == "10:00")
    assert item["justification"] == "none" and h["summary"]["to_justify"] >= 1
    r = client.post(f"/api/attendance/records/{item['id']}/justify", headers=mum,
                    json={"reason": "medical", "comment": "Dentiste"})
    assert r.status_code == 200 and r.json()["justification"] == "pending"
    assert client.post(f"/api/attendance/records/{item['id']}/justify", headers=mum,
                       json={"reason": "holidays"}).status_code == 400
    # Le père n'a pas encore donné son accord : il ne voit pas la page.
    dad = login(client, "karim.benali@exemple.ma")
    assert client.get(f"/api/attendance/children/{kid}", headers=dad).status_code == 403
    # Un autre parent ne peut pas justifier l'absence d'Inès.
    julie = login(client, "julie.martin@exemple.fr")
    assert client.post(f"/api/attendance/records/{item['id']}/justify", headers=julie,
                       json={"reason": "illness"}).status_code == 404

    admin = login(client, "admin")
    school = client.get("/api/attendance/school", params={"day": day}, headers=admin).json()
    pending = next(p for p in school["pending"] if p["id"] == item["id"])
    assert pending["reason"] == "medical" and pending["comment"] == "Dentiste" and pending["student"].startswith("Inès")
    assert any(r["id"] == item["id"] for r in school["of_day"])
    assert client.get("/api/attendance/school", headers=t).status_code == 403
    assert client.post(f"/api/attendance/records/{item['id']}/review", headers=t,
                       json={"decision": "accepted"}).status_code == 403
    r = client.post(f"/api/attendance/records/{item['id']}/review", headers=admin,
                    json={"decision": "accepted", "comment": "Merci"})
    assert r.status_code == 200 and r.json()["justification"] == "accepted"
    reviewed = notes(client, mum, "attendance.reviewed")
    assert reviewed and "accepté" in reviewed[0]["body"] and "Merci" in reviewed[0]["body"]
    assert client.post(f"/api/attendance/records/{item['id']}/justify", headers=mum,
                       json={"reason": "illness"}).status_code == 400  # déjà justifiée

    ines = login(client, "ines")
    mine = client.get("/api/attendance/me", headers=ines).json()
    assert any(i["id"] == item["id"] and i["justification"] == "accepted" for i in mine["items"])
    assert client.get(f"/api/attendance/children/{kid}", headers=ines).status_code == 403


def test_sms_only_when_enabled(seeded_db, client):
    from app.db import session_factory
    from app.tenancy import settings as st

    sent: list[tuple[str, str]] = []
    with session_factory(seeded_db)() as db:
        teacher = db.scalar(select(m.User).where(m.User.username == "martin"))
        sami = db.scalar(select(m.User).where(m.User.username == "sami"))
        day = date.today() - timedelta(days=2)
        att.save_call(db, teacher, COURSE, day, "14:00", [{"student_id": str(sami.id), "status": "absent"}],
                      sms_sender=lambda to, text: sent.append((to, text)))
        assert sent == []  # SMS désactivés par défaut
        inst = db.get(m.Institution, sami.institution_id)
        st.put(db, "institution", str(inst.id), "attendance.sms", True, by=None)
        att.save_call(db, teacher, COURSE, day, "15:00", [{"student_id": str(sami.id), "status": "absent"}],
                      sms_sender=lambda to, text: sent.append((to, text)))
        assert len(sent) == 1 and sent[0][0] == "+212600000004" and "Sami" in sent[0][1]
        rec = db.scalar(select(m.AttendanceRecord).join(m.AttendanceCall)
                        .where(m.AttendanceCall.slot == "15:00", m.AttendanceRecord.student_id == sami.id))
        assert rec.sms_status == "sent"
        db.rollback()
    assert sms.normalize("+212 600-000 001") == "+212600000001" and sms.normalize("abc") is None


def test_demo_data_is_idempotent(seeded_db, client):
    from app.db import session_factory

    with session_factory(seeded_db)() as db:
        first = demo_attendance.add(db)
        second = demo_attendance.add(db)
        assert len(first) == 3 and len(second) == 1
        db.rollback()
