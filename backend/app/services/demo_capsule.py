"""Tester les capsules sans dépendre du LLM, et comprendre pourquoi un élève n'en reçoit pas.

  - `capsules-status [--student tom]` : version de la base, capsules du chapitre et leur statut, puis l'exercice
    que le moteur conseille à l'élève, avec la règle appliquée et sa justification.
  - `demo-capsule [--student tom]` : valide la capsule du chapitre livrée avec le pack (erreur type M02 : diviser
    une inéquation par un nombre négatif sans changer le sens), puis rejoue pour l'élève le parcours qui la
    déclenche : l'erreur M02 revient sur E10 alors que l'intervention I02 a déjà été faite, elle est signalée au
    professeur, et la capsule est proposée. Ensuite, l'élève voit « Une capsule pour toi » dans « M'exercer ».

Les deux commandes passent par les mêmes fonctions que l'API : rien n'est simulé à côté du moteur.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m

DEMO_CAPSULE_TARGET = "M02"
WRONG_M02 = {"E10": ["-2x < 6", "x < -3"], "E12": ["-x <= 5", "x <= -5"], "V03": ["-5x >= 15", "x >= -3"]}
"""Réponses avec l'erreur M02 : on divise par un nombre négatif sans changer le sens."""


def _user(db: Session, username: str) -> m.User:
    u = db.scalar(select(m.User).where(m.User.username == username))
    if u is None:
        raise LookupError(f"Utilisateur inconnu : {username}")
    return u


def _course(db: Session, student: m.User) -> m.Course:
    from app.api.students import _resolve

    return _resolve(db, student, "me", None)[1]


def _teacher(db: Session, student: m.User) -> m.User:
    """Le professeur du cours de l'élève (vue enseignant : règle et justification visibles)."""
    crs = _course(db, student)
    t = db.get(m.User, crs.teacher_id) if crs.teacher_id else None
    return t or db.scalar(select(m.User).where(m.User.role == "admin").order_by(m.User.username))


def _next(db: Session, student: m.User) -> dict:
    from app.api.students import next_activity

    return next_activity(str(student.id), None, db, _teacher(db, student))


def status(db: Session, username: str = "tom") -> list[str]:
    from alembic.runtime.migration import MigrationContext

    out = []
    rev = MigrationContext.configure(db.connection()).get_current_revision()
    out.append(f"Base : migration {rev}" + ("" if rev and rev >= "0009" else
                                            "  ← il faut 0009 : .venv/bin/alembic upgrade head"))
    caps = db.scalars(select(m.Capsule).order_by(m.Capsule.target_code)).all()
    if not caps:
        out.append("Capsules : aucune  ← lancer .venv/bin/python -m app.cli load-pack")
    for c in caps:
        n = db.scalar(select(m.CapsuleResult.id).where(m.CapsuleResult.capsule_id == c.id).limit(1))
        out.append(f"Capsule {c.code} ({c.target_code}, {'IA' if c.origin == 'ai' else 'pack'}) : "
                   f"{ {'proposed': 'à relire', 'validated': 'validée', 'rejected': 'rejetée'}[c.status] }"
                   + (f" — {c.guard}" if c.guard else "") + (" — déjà faite par un élève" if n else ""))
    try:
        student = _user(db, username)
    except LookupError as exc:
        return [*out, str(exc)]
    nxt = _next(db, student)
    out.append(f"Conseillé à {username} : {nxt['kind']} {nxt.get('activity') or nxt.get('title') or ''} "
               f"[{nxt.get('rule')}]")
    out.append(f"  Pourquoi : {nxt.get('rationale')}")
    db.rollback()
    return out


def _answer(act) -> list[str]:
    sol = str(act.expected.get("solution", ""))
    return [sol if "x" in sol else f"x = {sol}"]


def prepare(db: Session, username: str = "tom") -> list[str]:
    """Capsule M02 validée, et l'élève amené au cas où elle lui est proposée."""
    from app.api.common import course_pack_row, load_pack_cached
    from app.api.students import AttemptIn, submit_attempt
    from app.services.capsules import decide

    out = []
    cap = db.scalar(select(m.Capsule).where(m.Capsule.target_kind == "misconception",
                                            m.Capsule.target_code == DEMO_CAPSULE_TARGET,
                                            m.Capsule.origin == "pack"))
    if cap is None:
        raise LookupError("Capsule « Quand le sens de l'inégalité change-t-il ? » absente : lancer d'abord "
                          ".venv/bin/python -m app.cli load-pack")
    student = _user(db, username)
    if cap.status == "proposed":
        teacher = _teacher(db, student)
        decide(db, cap, teacher, "validate")
        db.commit()
        out.append(f"Capsule « {cap.title} » validée (au nom de {teacher.username}).")
    elif cap.status == "rejected":
        raise LookupError(f"La capsule {cap.code} a été rejetée : {cap.guard or 'par un enseignant'}")
    else:
        out.append(f"Capsule « {cap.title} » déjà validée.")

    def attempt(activity: str, steps: list[str]) -> None:
        submit_attempt(str(student.id), AttemptIn(activity=activity, steps=steps), None, db, student)

    pack = load_pack_cached(db, course_pack_row(db, _course(db, student)))
    if _next(db, student)["kind"] != "capsule":
        attempt("E10", WRONG_M02["E10"])
        out.append(f"{username} : -2x < 6 donne « x < -3 » (le sens n'a pas changé), erreur type M02.")
        for _ in range(8):
            nxt = _next(db, student)
            act = nxt.get("activity")
            if nxt["kind"] == "capsule" or not act:
                break
            if nxt.get("misconception") == DEMO_CAPSULE_TARGET and act in WRONG_M02:
                attempt(act, WRONG_M02[act])
                out.append(f"{username} : {act} raté, encore l'erreur M02.")
            else:
                attempt(act, _answer(pack.activities[act]))
                out.append(f"{username} : {act} réussi.")
    nxt = _next(db, student)
    if nxt["kind"] == "capsule":
        out.append(f"OK : la prochaine étape de {username} est la capsule « {nxt['title']} ». "
                   f"Connectez-vous en {username} (mot de passe demo), menu « M'exercer ».")
    else:
        out.append(f"Pas de capsule pour {username} : {nxt['kind']} [{nxt.get('rule')}] — {nxt.get('rationale')}. "
                   "Son parcours a sans doute déjà avancé : .venv/bin/python -m app.cli reset-demo (efface les "
                   "données de démo), puis relancer cette commande.")
    return out
