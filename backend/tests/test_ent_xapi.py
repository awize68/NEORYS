"""Connexion par l'ENT (Keycloak, OIDC), comptes créés sans le professeur, traces xAPI (docs/11)."""
from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app import models as m
from app.config import get_settings
from app.services.provisioning import ProvisioningError, display_name, profile_from_claims, provision
from app.tenancy import refs

UAI = "0999999Z"


def claims(**kw):
    base = {"sub": str(uuid.uuid4()), "ent_uai": UAI, "ent_profils": ["National_elv"], "ent_classes": ["3A##3e A"],
            "given_name": "Lina", "family_name": "Exemple"}
    return base | kw


# --------------------------------------------------------------------------- attributs ENT -> profil NEORYS
def test_profiles_names_and_classes():
    s = get_settings()
    p = profile_from_claims(claims(ent_ido="abc"), s)
    assert (p.role, p.subject, p.classes) == ("student", "abc", [("3A", "3e A")])
    assert display_name(p, s) == "Lina E."  # minimisation : prénom et initiale
    t = profile_from_claims(claims(ent_profils=["National_ens"], ent_matieres=["MATHÉMATIQUES"], ent_civilite="M.",
                                   given_name="Paul", family_name="Bernard"), s)
    assert (t.role, t.disciplines, display_name(t, s)) == ("teacher", ["mathematiques"], "M. Bernard")
    assert profile_from_claims(claims(ent_profils="National_elv", ent_classes="3B"), s).classes == [("3B", "3B")]
    par = profile_from_claims(claims(ent_profils=["National_tut"], ent_enfants=["ent-demo-1001"],
                                     given_name="Alex", family_name="Fictif"), s)
    assert (par.role, par.children, display_name(par, s)) == ("parent", ["ent-demo-1001"], "Alex Fictif")
    # un élève ne transmet pas d'enfants, même si l'attribut est là par erreur
    assert profile_from_claims(claims(ent_enfants=["x"]), s).children == []
    with pytest.raises(ProvisioningError):  # direction, vie scolaire : pas encore d'accès
        profile_from_claims(claims(ent_profils=["National_dir"]), s)
    with pytest.raises(ProvisioningError):
        profile_from_claims(claims(ent_uai=None), s)


# --------------------------------------------------------------------------- comptes créés à la connexion
def test_demo_accounts_are_found_by_their_opaque_id(db):
    tom = provision(db, claims(ent_ido="ent-demo-1002", given_name="Tom", family_name="Fictif"))
    assert tom.username == "tom" and tom.display_name == "Tom (élève B)"  # compte et traces de la démo


def test_new_student_joins_her_class_then_changes_class(db):
    u = provision(db, claims(ent_ido="new-1"))
    assert u.role == "student" and u.email is None and u.password_hash == "!ent"
    g3a = db.get(m.Group, refs.find(db, refs.ENT_CLASS, "group", "3A", scope_id=u.institution_id))
    assert db.get(m.GroupMember, (g3a.id, u.id)) is not None
    assert provision(db, claims(ent_ido="new-1")).id == u.id  # deuxième connexion : même compte
    provision(db, claims(ent_ido="new-1", ent_classes=["3C##3e C"]))
    db.expire_all()
    assert db.get(m.GroupMember, (g3a.id, u.id)) is None
    g3c = db.get(m.Group, refs.find(db, refs.ENT_CLASS, "group", "3C", scope_id=u.institution_id))
    assert g3c.label == "3e C" and db.get(m.GroupMember, (g3c.id, u.id)) is not None


def test_new_teacher_gets_a_ready_course_without_typing_anything(db):
    t = provision(db, claims(ent_ido="prof-2", ent_profils=["National_ens"], ent_classes=["3B##3e B"],
                             ent_matieres=["MATHEMATIQUES"], ent_civilite="M.", family_name="Bernard"))
    crs = db.scalar(select(m.Course).where(m.Course.teacher_id == t.id))
    assert crs.label == "Mathématiques — 3e B" and crs.discipline == "mathematiques"
    assert db.scalar(select(m.CoursePack).where(m.CoursePack.course_id == crs.id)) is not None
    assert db.scalar(select(m.LearningSession).where(m.LearningSession.course_id == crs.id)) is not None
    # Mme Martin tient déjà la 3e A : un collègue qui s'y connecte ne lui prend pas son cours
    other = provision(db, claims(ent_ido="prof-3", ent_profils=["National_ens"], ent_matieres=["MATHEMATIQUES"]))
    martin_course = db.scalar(select(m.Course).where(m.Course.code == "CRS-MATH-3A"))
    assert martin_course.teacher_id != other.id


def test_parent_is_linked_to_the_children_the_ent_gives(db):
    parent = provision(db, claims(ent_ido="par-1", ent_profils=["National_tut"], ent_classes=[],
                                  ent_enfants=["ent-demo-1001", "inconnu-42"], given_name="Alex",
                                  family_name="Fictif"))
    ines = db.scalar(select(m.User).where(m.User.username == "ines"))
    links = db.scalars(select(m.Guardianship).where(m.Guardianship.guardian_id == parent.id)).all()
    assert parent.role == "parent" and parent.email is None and parent.phone is None
    assert [g.student_id for g in links] == [ines.id]  # l'enfant inconnu de NEORYS est ignoré
    assert links[0].consent_at is None  # le parent donnera son consentement à sa première visite
    # aucune classe créée ni rejointe pour un parent
    assert db.scalar(select(m.GroupMember).where(m.GroupMember.user_id == parent.id)) is None
    # l'ENT ne lui attribue plus cet enfant : le lien disparaît
    provision(db, claims(ent_ido="par-1", ent_profils=["National_tut"], ent_classes=[], ent_enfants=[]))
    db.expire_all()
    assert db.scalar(select(m.Guardianship).where(m.Guardianship.guardian_id == parent.id)) is None


def test_unknown_school_is_refused(db):
    with pytest.raises(ProvisioningError, match="pas encore inscrit"):
        provision(db, claims(ent_uai="0000001A"))


# --------------------------------------------------------------------------- flux OIDC complet (Keycloak simulé)
ISSUER = "http://kc.test/realms/neorys"


@pytest.fixture
def fake_keycloak(monkeypatch):
    from app.auth import oidc

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())) | {"kid": "k1", "use": "sig",
                                                                                "alg": "RS256"}
    state: dict = {"claims": {}}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={
                "issuer": ISSUER, "authorization_endpoint": ISSUER + "/protocol/openid-connect/auth",
                "token_endpoint": ISSUER + "/protocol/openid-connect/token",
                "jwks_uri": ISSUER + "/protocol/openid-connect/certs",
                "end_session_endpoint": ISSUER + "/protocol/openid-connect/logout"})
        if req.url.path.endswith("/certs"):
            return httpx.Response(200, json={"keys": [jwk]})
        if req.url.path.endswith("/token"):
            form = parse_qs(req.content.decode())
            assert form["code"] == ["code-ok"] and form["code_verifier"][0]
            assert req.headers["authorization"].startswith("Basic ")
            now = datetime.now(UTC)
            tok = jwt.encode({"iss": ISSUER, "aud": "neorys", "iat": now, "exp": now + timedelta(minutes=5),
                              "nonce": state["nonce"]} | state["claims"], key, algorithm="RS256",
                             headers={"kid": "k1"})
            return httpx.Response(200, json={"id_token": tok, "access_token": "x", "token_type": "Bearer"})
        return httpx.Response(404)

    s = get_settings()
    for k, v in {"oidc_enabled": True, "oidc_issuer": ISSUER, "oidc_client_secret": "secret",
                 "oidc_idp_hint": "ent-demo"}.items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(oidc, "_transport", httpx.MockTransport(handler))
    oidc.reset_cache()
    yield state
    oidc.reset_cache()


@pytest.fixture
def client(seeded_db):
    from fastapi.testclient import TestClient

    from app.db import session_factory
    from app.main import app
    from app.services.seed import reset_demo
    from tests.conftest import DATA_DIR

    yield TestClient(app)
    with session_factory(seeded_db)() as db:
        reset_demo(db, DATA_DIR)


def _ent_login(client, kc, user_claims, *, state_override=None, nonce_override=None):
    start = client.post("/api/auth/oidc/start", json={"redirect_uri": "http://app.test/connexion/ent"}).json()
    q = parse_qs(urlparse(start["authorization_url"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["kc_idp_hint"] == ["ent-demo"]
    kc["nonce"] = nonce_override or q["nonce"][0]
    kc["claims"] = user_claims
    return client.post("/api/auth/oidc/exchange", json={"code": "code-ok", "state": state_override or q["state"][0],
                                                        "flow": start["flow"]})


def test_full_ent_login(client, fake_keycloak):
    assert client.get("/api/auth/oidc/config").json() == {"enabled": True, "label": "Se connecter avec l'ENT"}
    r = _ent_login(client, fake_keycloak, claims(ent_ido="ent-demo-1001", given_name="Inès", family_name="Fictif"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["username"] == "ines" and body["logout_url"].startswith(ISSUER)
    assert "post_logout_redirect_uri=http%3A%2F%2Fapp.test%2Fconnexion" in body["logout_url"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}).json()
    assert me["courses"][0]["code"] == "CRS-MATH-3A"
    # les comptes ENT n'apparaissent pas parmi les comptes de démonstration (ils n'ont pas de mot de passe)
    _ent_login(client, fake_keycloak, claims(ent_ido="new-2"))
    names = [a["username"] for a in client.get("/api/auth/demo-accounts").json()["accounts"]]
    assert not any(n.startswith("ent-") for n in names)


def test_parent_logs_in_through_the_ent_then_consents(client, fake_keycloak):
    r = _ent_login(client, fake_keycloak, claims(ent_ido="par-2", ent_profils=["National_tut"], ent_classes=[],
                                                 ent_enfants=["ent-demo-1001"], given_name="Alex",
                                                 family_name="Fictif"))
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "parent"
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    kids = client.get("/api/parent/children", headers=h).json()
    kids = kids.get("children", kids) if isinstance(kids, dict) else kids
    assert [k["display_name"] for k in kids] == ["Inès (élève A)"] and kids[0]["consent"] is False


def test_ent_login_rejects_forged_answers(client, fake_keycloak):
    assert _ent_login(client, fake_keycloak, claims(), state_override="autre").status_code == 401
    assert _ent_login(client, fake_keycloak, claims(), nonce_override="rejoue").status_code == 401
    r = _ent_login(client, fake_keycloak, claims(ent_profils=["National_dir"]))
    assert r.status_code == 403 and r.json()["logout_url"]  # de quoi fermer la session ENT
    assert client.post("/api/auth/oidc/start", json={"redirect_uri": "http://evil.test/ailleurs"}).status_code == 400


def test_ent_login_disabled_by_default(client):
    assert client.get("/api/auth/oidc/config").json()["enabled"] is False
    assert client.post("/api/auth/oidc/start", json={"redirect_uri": "http://a/connexion/ent"}).status_code == 404


# --------------------------------------------------------------------------- traces xAPI
def _login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "demo"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_answers_and_hints_are_written_as_xapi(client, seeded_db):
    from app.db import session_factory
    from app.services import xapi

    s = get_settings()
    ines = _login(client, "ines")
    attempt = str(uuid.uuid4())
    work = {"activity": "V05", "steps": ["6x = 18", "x = 18 - 6"], "attempt_id": attempt}
    hint = client.post("/api/tutor/hints", json=work, headers=ines).json()
    r = client.post("/api/students/me/attempts", headers=ines,
                    json={"activity": "V05", "steps": ["6x = 18", "x = 18/6", "x = 3"], "attempt_id": attempt})
    ev_id = uuid.UUID(r.json()["created_event"])
    with session_factory(seeded_db)() as db:
        ev = db.scalar(select(m.XapiStatement).where(m.XapiStatement.source_id == ev_id)).statement
        hs = db.scalar(select(m.XapiStatement).where(m.XapiStatement.source_id == uuid.UUID(hint["id"]))).statement
        ines_id = db.scalar(select(m.User.id).where(m.User.username == "ines"))
        assert ev["verb"]["id"] == xapi.ANSWERED and ev["result"]["success"] is True
        assert ev["result"]["extensions"][xapi.ext(s, "hint-level")] == 1
        assert ev["context"]["registration"] == attempt
        assert ev["context"]["extensions"][xapi.ext(s, "knowledge-components")]
        assert hs["verb"]["id"].endswith("/verbs/requested-hint")
        assert ev["actor"]["account"]["name"] == hs["actor"]["account"]["name"] == xapi.pseudonym(ines_id)
        # minimisation : ni nom, ni identifiant interne, ni lignes écrites par l'élève
        text = json.dumps([ev, hs], ensure_ascii=False)
        assert "Inès" not in text and "ines" not in text and str(ines_id) not in text and "18/6" not in text
        # rejouer le rattrapage ne duplique rien
        assert xapi.backfill(db) == {"learning_event": 0, "hint_request": 0, "capsule_result": 0, "exam_attempt": 0}
        out = io.StringIO()
        xapi.export_bkt(db, out)
        rows = list(csv.DictReader(io.StringIO(out.getvalue())))
        mine = [x for x in rows if x["user_id"] == xapi.pseudonym(ines_id) and x["activity"] == "V05"]
        assert mine and mine[-1]["correct"] == "1" and mine[-1]["hint_level"] == "1"
        assert xapi.forget(db, ines_id) > 0


def test_demo_seed_writes_xapi_for_every_trace(db):
    n_events = len(db.scalars(select(m.LearningEvent.id)).all())
    n_stmts = len(db.scalars(select(m.XapiStatement.id).where(m.XapiStatement.source_type == "learning_event")).all())
    assert n_events and n_stmts == n_events


def test_push_to_an_external_lrs(db, monkeypatch):
    from app.services import xapi

    got = []

    def lrs(req: httpx.Request) -> httpx.Response:
        assert req.headers["x-experience-api-version"] == "1.0.3"
        got.extend(json.loads(req.content))
        return httpx.Response(200, json=[])

    monkeypatch.setattr(get_settings(), "xapi_lrs_url", "http://lrs.test/xAPI")
    monkeypatch.setattr(db, "commit", db.flush)  # la transaction du test reste annulable
    sent = xapi.push(db, httpx.Client(transport=httpx.MockTransport(lrs)), batch=20)  # plusieurs lots
    assert sent == len(got) > 20 and xapi.push(db, httpx.Client(transport=httpx.MockTransport(lrs))) == 0
