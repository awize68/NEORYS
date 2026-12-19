"""Simulateur Moodle : tester le bouton « Mon tuteur », la lecture des notes et le message sous la moyenne sans
installer Moodle (CLI `demo-moodle`, mode démonstration uniquement).

Il imite ce que fait un vrai Moodle, avec les mêmes échanges :
  - la plateforme « Moodle de démonstration » est déclarée comme une vraie (émetteur, client, déploiement) ;
  - le lancement passe par le vrai chemin LTI 1.3 : `/api/lti/login`, puis la page d'autorisation simulée
    (`/api/lti/demo/auth`), qui poste un jeton d'identité SIGNÉ par la clé de la plateforme simulée, vérifié
    par NEORYS comme celui de Moodle ;
  - les services web (notes, comptes, messages) répondent avec un carnet de notes fictif du cours de 3e A.
"""
from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.services import lti
from app.tenancy import refs

ISSUER, CLIENT, DEPLOYMENT, CONTEXT = "https://moodle.demo.neorys", "neorys-demo", "1", "101"
COURSE = "CRS-MATH-3A"
USERS = {"martin": (1001, "Instructor", "Claire", "Martin"), "ines": (2001, "Learner", "Inès", "Benali"),
         "sami": (2002, "Learner", "Sami", "Haddad"), "tom": (2003, "Learner", "Tom", "Leroy")}
ITEMS = [(501, "Contrôle n°2 — Résoudre une équation du premier degré", {"ines": 7, "sami": 13.5, "tom": 9}),
         (502, "Contrôle n°1 — Nombres relatifs et opérations inverses", {"ines": 12, "sami": 15, "tom": 11})]
SENT: list[dict[str, Any]] = []
"""Messages « envoyés » dans le Moodle simulé (lus par les tests et l'écran Moodle)."""
QUIZZES: dict[int, dict[str, Any]] = {}
"""Tests Moodle simulés : {id: {name, timeclose, attempts: {userid: [tentative]}}} (voir `pass_test`)."""


def _key() -> tuple[bytes, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    path = lti.key_dir() / "demo_platform_key.pem"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    pem = path.read_bytes()
    return pem, "demo-" + hashlib.sha256(pem).hexdigest()[:8]


def platform(db: Session) -> m.LtiPlatform | None:
    return db.scalar(select(m.LtiPlatform).where(m.LtiPlatform.issuer == ISSUER, m.LtiPlatform.client_id == CLIENT))


def setup(db: Session, tool_url: str = "http://localhost:5173") -> list[str]:
    crs = db.scalar(select(m.Course).where(m.Course.code == COURSE))
    if crs is None:
        raise LookupError(f"Cours de démonstration {COURSE} absent : lancez d'abord reset-demo.")
    inst = db.get(m.Institution, crs.institution_id)
    country = db.get(m.Country, inst.country)
    if not country.pack_code:  # barème français (/20, moyenne à 10), comme la démo des annales
        from app.country_packs import service as cps

        cps.assign(db, country.code, "fr")
    p = platform(db)
    if p is None:
        p = m.LtiPlatform(institution_id=crs.institution_id, issuer=ISSUER, client_id=CLIENT, tool_url=tool_url)
        db.add(p)
    p.name, p.deployment_ids, p.auth_login_url = "Moodle de démonstration", [DEPLOYMENT], "/api/lti/demo/auth"
    p.jwks, p.jwks_url, p.ws_url, p.ws_token = lti.public_jwks(*_key()), "", "demo:", "demo"
    p.send_messages = p.active = True
    db.flush()
    if not refs.find(db, lti.provider_of(p), "course", CONTEXT):
        refs.set_ref(db, lti.provider_of(p), "course", crs.id, CONTEXT)
    from app.services import moodle

    r = moodle.sync(db, p)
    return [f"Plateforme « {p.name} » prête, cours {crs.label} rattaché au cours Moodle {CONTEXT}.",
            f"Notes lues : {r['grades']} ({r['items']} nouveaux contrôles), messages envoyés : {r['messages']}.",
            "Essai : connectez-vous en Responsable, menu Outils → Moodle, « Mon tuteur, comme ines »."]


# --------------------------------------------------------------------------- services web simulés
def ws(function: str, params: dict[str, Any]) -> Any:
    if function == "gradereport_user_get_grade_items":
        if str(params.get("courseid")) != CONTEXT:
            return {"usergrades": []}
        now = int(time.time())
        return {"usergrades": [
            {"courseid": int(CONTEXT), "userid": uid, "gradeitems": [
                {"id": iid, "itemname": name, "itemtype": "mod", "graderaw": notes[u], "grademin": 0, "grademax": 20,
                 "gradedategraded": now - (60 if iid == 501 else 86400 * 9)} for iid, name, notes in ITEMS]
                + [{"id": 900, "itemname": None, "itemtype": "course", "graderaw": 10, "grademax": 20}]}
            for u, (uid, role, _, _) in USERS.items() if role == "Learner"]}
    if function == "core_user_get_users_by_field":
        ids = {str(v) for v in params.get("values", [])}
        return [{"id": uid, "username": u} for u, (uid, _, _, _) in USERS.items() if str(uid) in ids]
    if function == "core_message_send_instant_messages":
        for msg in params.get("messages", []):
            SENT.append(dict(msg))
        return [{"msgid": len(SENT)}]
    if function == "mod_quiz_get_quizzes_by_courses":
        if CONTEXT not in {str(c) for c in params.get("courseids", [])}:
            return {"quizzes": []}
        return {"quizzes": [{"id": qid, "course": int(CONTEXT), "name": q["name"], "timeclose": q["timeclose"]}
                            for qid, q in QUIZZES.items()]}
    if function == "mod_quiz_get_user_attempts":
        q = QUIZZES.get(int(params["quizid"]))
        atts = (q or {}).get("attempts", {}).get(int(params["userid"]), [])
        return {"attempts": [{k: a[k] for k in ("id", "state", "timefinish")} for a in atts]}
    if function == "mod_quiz_get_attempt_review":
        for q in QUIZZES.values():
            for atts in q["attempts"].values():
                for a in atts:
                    if a["id"] == int(params["attemptid"]):
                        return {"attempt": {"id": a["id"]}, "questions": a["questions"]}
        return {"exception": "invalidrecord", "message": "attempt"}
    return {"exception": "invalid_function", "message": function}


# --------------------------------------------------------------------------- test Moodle simulé
def question_html(slot: int, statement: str, ref_line: str, choices: list[str], checked: int | None) -> str:
    """Correction d'un QCM telle que la rend Moodle 5.1 (qtype_multichoice) dans mod_quiz_get_attempt_review."""
    radios = []
    for i, text in enumerate(choices):
        ident = f"q9:{slot}_answer{i}"
        on = ' checked="checked"' if checked == i else ""
        radios.append(f'<div class="r{i % 2}"><input type="radio" name="q9:{slot}_answer" value="{i}" id="{ident}" '
                      f'aria-labelledby="{ident}_label" disabled="disabled"{on} class="form-check-input">'
                      f'<div class="d-flex w-auto" id="{ident}_label" data-region="answer-label">'
                      f'<span class="answernumber">{"abcd"[i]}. </span><div class="flex-fill ms-1">{escape(text)}</div>'
                      f'</div></div>')
    return (f'<div id="question-9-{slot}" class="que multichoice deferredfeedback"><div class="content">'
            f'<div class="formulation clearfix"><div class="qtext"><p>{escape(statement)}</p>'
            f'<p><small>{escape(ref_line)}</small></p></div><div class="ablock"><div class="answer">{"".join(radios)}'
            f'</div></div></div></div></div>')


def pass_test(test: m.ClassTest, answers: dict[str, dict[str, int]], *, quiz_id: int = 7001,
              timeclose: int = 0, decsep: str = ",") -> None:
    """La classe passe dans le Moodle simulé le test importé depuis NEORYS. `answers` : {élève: {Q1: n° du choix}}
    (choix dans l'ordre du contrôle NEORYS : 0 = la bonne réponse). Moodle mélange les choix : on les renverse."""
    from app.services.class_tests import ref_line

    attempts: dict[int, list[dict[str, Any]]] = {}
    for n, (user, picks) in enumerate(answers.items()):
        uid = USERS[user][0]
        questions = []
        for slot, q in enumerate(test.questions, start=1):
            shown = list(reversed(q["choices"]))
            pick = picks.get(q["id"])
            checked = None if pick is None else len(shown) - 1 - pick
            right = pick == 0
            mark = f"{q['points'] if right else 0:.2f}".replace(".", decsep)
            questions.append({"slot": slot, "type": "multichoice", "mark": mark, "maxmark": q["points"],
                              "state": "gradedright" if right else "gradedwrong",
                              "html": question_html(slot, q["statement"], ref_line(test, q),
                                                    [c["text"] for c in shown], checked)})
        attempts[uid] = [{"id": quiz_id * 100 + n, "state": "finished", "timefinish": int(time.time()) - 600,
                          "questions": questions}]
    QUIZZES[quiz_id] = {"name": test.title, "timeclose": timeclose, "attempts": attempts}


def demo_quiz(db: Session) -> list[str]:
    """CLI `demo-moodle-quiz` : la classe de 3e A passe dans le Moodle simulé le dernier contrôle validé."""
    crs = db.scalar(select(m.Course).where(m.Course.code == COURSE))
    p = platform(db)
    test = db.scalar(select(m.ClassTest).where(m.ClassTest.course_id == crs.id, m.ClassTest.status == "validated")
                     .order_by(m.ClassTest.validated_at.desc())) if crs else None
    if p is None or test is None:
        raise LookupError("Lancez d'abord demo-moodle, puis préparez et validez un contrôle dans NEORYS.")
    wrong = {q["id"]: next((i for i, c in enumerate(q["choices"]) if c["misconception"]), 1) for q in test.questions}
    answers = {"ines": wrong, "tom": {q["id"]: (0 if i % 2 else wrong[q["id"]]) for i, q in enumerate(test.questions)},
               "sami": {q["id"]: 0 for q in test.questions}}
    pass_test(test, answers)
    from app.services import moodle

    r = moodle.sync(db, p, only=crs)
    return [f"Test « {test.title} » passé par Inès, Tom et Sami dans le Moodle simulé.",
            f"Résultats lus : {r['tests']['results']} réponses, {r['tests']['traces']} traces d'apprentissage."]


# --------------------------------------------------------------------------- page d'autorisation simulée
def start_url(username: str) -> str:
    uid = USERS[username][0]
    from urllib.parse import urlencode

    return "/api/lti/login?" + urlencode({"iss": ISSUER, "login_hint": str(uid), "client_id": CLIENT,
                                          "target_link_uri": "/", "lti_deployment_id": DEPLOYMENT})


def auth_page(params: dict[str, str]) -> str:
    """Ce que fait Moodle sur /mod/lti/auth.php : signe le jeton d'identité et le poste à NEORYS."""
    user = next((u for u, v in USERS.items() if str(v[0]) == params.get("login_hint")), None)
    if user is None or params.get("client_id") != CLIENT:
        raise lti.LtiError("Utilisateur inconnu du Moodle de démonstration.", 404)
    uid, role, given, family = USERS[user]
    pem, kid = _key()
    now = datetime.now(UTC)
    claims = {"iss": ISSUER, "aud": CLIENT, "sub": str(uid), "nonce": params.get("nonce", ""), "iat": now,
              "exp": now + timedelta(minutes=5), "given_name": given, "family_name": family,
              lti.CLAIM + "message_type": "LtiResourceLinkRequest", lti.CLAIM + "version": "1.3.0",
              lti.CLAIM + "deployment_id": DEPLOYMENT, lti.CLAIM + "target_link_uri": "/",
              lti.CLAIM + "resource_link": {"id": "mon-tuteur", "title": "Mon tuteur"},
              lti.CLAIM + "roles": [f"http://purl.imsglobal.org/vocab/lis/v2/membership#{role}"],
              lti.CLAIM + "context": {"id": CONTEXT, "label": "3A-MATHS", "title": "Mathématiques 3e A"},
              lti.CLAIM + "ext": {"user_username": user, "lms": "moodle-2"}}
    token = jwt.encode(claims, pem, algorithm="RS256", headers={"kid": kid})
    return post_form("/api/lti/launch", {"id_token": token, "state": params.get("state", "")},
                     "Moodle de démonstration : ouverture de NEORYS…")


def post_form(action: str, fields: dict[str, str], message: str) -> str:
    inputs = "".join(f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k, v in fields.items())
    return (f'<!doctype html><meta charset="utf-8"><title>Moodle</title><p>{escape(message)}</p>'
            f'<form id="f" method="post" action="{escape(action)}">{inputs}</form>'
            '<script>document.getElementById("f").submit()</script>')
