"""Moodle (LTI 1.3) : bouton « Mon tuteur », notes lues par NEORYS, message sous la moyenne, remédiation."""
from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.services import demo_moodle, lti, moodle


@pytest.fixture(scope="module")
def client(seeded_db):
    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo

    demo_moodle.SENT.clear()
    with session_factory(seeded_db)() as db:
        demo_moodle.setup(db, "http://testserver")
        db.commit()
    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db)


def login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def form_fields(html: str) -> dict[str, str]:
    return {k: unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', html)}


def launch_as(client, user: str) -> tuple[dict, dict]:
    """Chemin complet d'un clic sur « Mon tuteur » : connexion initiée par Moodle, page d'autorisation de Moodle,
    jeton d'identité posté à NEORYS, ticket à usage unique échangé contre une session."""
    r = client.get(f"/api/lti/demo/start?user={user}", follow_redirects=False)
    r = client.get(r.headers["location"], follow_redirects=False)  # /api/lti/login
    assert r.status_code == 302, r.text
    auth = urlparse(r.headers["location"])
    q = {k: v[0] for k, v in parse_qs(auth.query).items()}
    assert q["redirect_uri"] == "http://testserver/api/lti/launch" and q["response_mode"] == "form_post"
    fields = form_fields(client.get(r.headers["location"]).text)  # Moodle signe le jeton et le poste
    r = client.post("/api/lti/launch", data=fields)
    assert r.status_code == 200 and "/connexion/moodle#t=" in r.text, r.text
    ticket = re.search(r"#t=([^\"]+)\"", r.text).group(1)
    out = client.post("/api/lti/exchange", json={"ticket": ticket})
    assert out.status_code == 200, out.text
    again = client.post("/api/lti/exchange", json={"ticket": ticket})
    assert again.status_code == 401  # le ticket ne sert qu'une fois
    return out.json(), fields


def test_grades_are_read_and_students_below_pass_mark_get_a_moodle_message(client):
    # Inès 7/20 et Tom 9/20 au contrôle n°2 ; Sami 13,5 : pas de message. Une relecture n'en renvoie pas.
    assert sorted(msg["touserid"] for msg in demo_moodle.SENT) == [2001, 2003]
    assert all("Retravaille ce contrôle avec ton tuteur" in msg["text"] for msg in demo_moodle.SENT)
    admin = login(client, "admin")
    p = client.get("/api/lti/platforms", headers=admin).json()[0]
    assert p["courses"] == [{"context": "101", "course": {"code": "CRS-MATH-3A", "label": "Mathématiques — 3e A"}}]
    assert "ws_token" not in p and p["has_ws_token"]
    r = client.post(f"/api/lti/platforms/{p['id']}/sync", headers=admin).json()
    assert r["last_sync_report"]["messages"] == 0 and len(demo_moodle.SENT) == 2


def test_my_tutor_button_opens_the_pending_remediation_without_password(client):
    out, fields = launch_as(client, "ines")
    assert out["user"]["username"] == "ines"  # même identifiant de connexion : le compte existant est retrouvé
    assert out["target"].startswith("/moi/notes/")
    h = {"Authorization": f"Bearer {out['access_token']}"}
    plan = client.get("/api/grades/me/" + out["target"].rsplit("/", 1)[1], headers=h).json()
    assert plan["score"] == 7 and plan["below"] and plan["max"] == 20
    assert [p["key"] for p in plan["parts"]][0] == "maths-equations-inequations-1/C3"
    assert plan["parts"][0]["steps"] and plan["progress"]["total"] >= 3 and not plan["done"]
    mine = client.get("/api/grades/me", headers=h).json()
    assert [(g["name"][:13], g["score"], g["below"]) for g in mine["grades"]] == \
        [("Contrôle n°2 ", 7, True), ("Contrôle n°1 ", 12, False)]
    # Le même jeton d'identité ne peut pas resservir.
    assert client.post("/api/lti/launch", data=fields).status_code == 401


def test_forged_or_foreign_launch_is_refused(client, seeded_db):
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app.db import session_factory

    r = client.get(demo_moodle.start_url("tom"), follow_redirects=False)
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    good = form_fields(demo_moodle.auth_page(q))
    claims = jwt.decode(good["id_token"], options={"verify_signature": False})
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    kid = jwt.get_unverified_header(good["id_token"])["kid"]
    forged = jwt.encode(claims, other, algorithm="RS256", headers={"kid": kid})
    assert client.post("/api/lti/launch", data={"id_token": forged, "state": good["state"]}).status_code == 401
    with session_factory(seeded_db)() as db:
        p = demo_moodle.platform(db)
        p.deployment_ids = ["autre"]
        db.commit()
        try:
            r = client.post("/api/lti/launch", data=good)
            assert r.status_code == 403 and "déploiement" in r.text
        finally:
            p.deployment_ids = [demo_moodle.DEPLOYMENT]
            db.commit()


def test_unknown_moodle_student_is_created_and_joins_the_linked_class(db):
    p = demo_moodle.platform(db)
    claims = {"sub": "3999", "given_name": "Yasmine", "family_name": "Amrani",
              lti.CLAIM + "roles": ["http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"],
              lti.CLAIM + "context": {"id": demo_moodle.CONTEXT, "title": "Mathématiques 3e A"}}
    u = lti.provision(db, p, claims)
    crs = lti.context_course(db, p, u, claims)
    assert (u.role, u.display_name, u.email, u.username.startswith("lti-")) == ("student", "Yasmine A.", None, True)
    assert crs.code == "CRS-MATH-3A" and db.get(m.GroupMember, (crs.group_id, u.id)) is not None
    assert lti.provision(db, p, claims).id == u.id  # deuxième clic : même compte
    with pytest.raises(lti.LtiError):
        admin_only = ["http://purl.imsglobal.org/vocab/lis/v2/system/person#Administrator"]
        lti.provision(db, p, claims | {lti.CLAIM + "roles": admin_only})
    db.rollback()


def test_teacher_can_correct_competencies_without_having_to(client):
    martin, ines = login(client, "martin"), login(client, "ines")
    items = client.get("/api/grades/courses/CRS-MATH-3A", headers=martin).json()
    c2 = next(i for i in items["items"] if i["name"].startswith("Contrôle n°2"))
    assert c2["source"] == "auto" and c2["below"] == 2 and c2["messaged"] == 2 and c2["average"] == 9.8
    assert client.get("/api/grades/courses/CRS-MATH-3A", headers=ines).status_code == 403
    r = client.patch(f"/api/grades/items/{c2['id']}", headers=martin,
                     json={"competencies": ["maths-equations-inequations-1/C2"]})
    fixed = next(i for i in r.json()["items"] if i["id"] == c2["id"])
    assert fixed["competencies"] == ["maths-equations-inequations-1/C2"] and fixed["source"] == "teacher"
    assert client.patch(f"/api/grades/items/{c2['id']}", headers=martin,
                        json={"competencies": ["autre-pack/C9"]}).status_code == 422
    r = client.patch(f"/api/grades/items/{c2['id']}", headers=martin, json={"competencies": None})
    assert next(i for i in r.json()["items"] if i["id"] == c2["id"])["source"] == "auto"


def test_real_moodle_web_services_are_called_with_moodle_parameters(db):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        form = dict(parse_qs(request.content.decode()))
        calls.append({k: v[0] for k, v in form.items()})
        fn = calls[-1]["wsfunction"]
        if fn == "core_message_send_instant_messages":
            return httpx.Response(200, json=[{"msgid": 7}])
        return httpx.Response(200, json={"exception": "webservice_access_exception", "message": "Accès refusé"})

    p = m.LtiPlatform(institution_id=demo_moodle.platform(db).institution_id, issuer="https://moodle.lycee.test",
                      client_id="abc", auth_login_url="", ws_url="https://moodle.lycee.test/webservice/rest/server.php",
                      ws_token="secret")
    lti._transport = httpx.MockTransport(handler)
    try:
        moodle.ws(p, "core_message_send_instant_messages", messages=[{"touserid": 5, "text": "x", "textformat": 1}])
        assert calls[0]["messages[0][touserid]"] == "5" and calls[0]["wstoken"] == "secret"
        assert calls[0]["moodlewsrestformat"] == "json"
        with pytest.raises(moodle.MoodleError, match="Accès refusé"):
            moodle.ws(p, "gradereport_user_get_grade_items", courseid=3)
    finally:
        lti._transport = None
    assert db.scalar(select(m.LtiPlatform).where(m.LtiPlatform.issuer == p.issuer)) is None
