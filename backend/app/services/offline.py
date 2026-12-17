"""Hors connexion d'abord (lot S5, décisions D26 et D27).

- `bundle` prépare ce que le téléphone garde pour travailler sans réseau : pour chaque exercice du chapitre, le kit
  du moteur léger (empreintes de la réponse attendue et des erreurs types) et les échelles d'indices déjà calculées
  par le tuteur du serveur, dans la langue du chapitre. La réponse attendue n'est jamais envoyée en clair.
- `sync` reçoit la file d'envoi du téléphone. Les traces sont en ajout seul : chacune porte un identifiant créé sur
  le téléphone, et un renvoi ne crée pas de doublon. Le serveur rejoue l'analyse complète ; si elle diffère de la
  correction provisoire du téléphone, c'est le serveur qui compte et l'écart est journalisé.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import course_pack_row, pick_session, sessions_of
from app.core.hints import next_hint
from app.core.recommender import playable
from app.domain_engines import Response, engine_for
from app.domain_engines.base import DomainEngine
from app.i18n.messages import tr
from app.packs.schema import Activity, Pack
from app.services import xapi
from app.services.pipeline import recompute_student

BUNDLE_FORMAT = 1
MAX_BATCH = 500


# --------------------------------------------------------------------------- paquet téléchargé
def _ladder(pack: Pack, engine: DomainEngine, act: Activity, resp: Response) -> list[dict[str, Any]]:
    """Indices successifs que le tuteur du serveur donnerait pour cette réponse (niveaux 1 à 4)."""
    previous: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for _ in range(6):
        h = next_hint(pack, engine, act, resp, previous)
        if not h.counts or h.exhausted:
            break
        out.append(h.as_dict() | {"id": None})
        previous[h.focus or ""] = h.level
    return out


def activity_kit(pack: Pack, engine: DomainEngine, act: Activity) -> dict[str, Any]:
    kit = engine.light_kit(act, pack.misconceptions_for(act))
    samples = kit.pop("_samples", {}) if kit else {}
    hints: dict[str, list[dict[str, Any]]] = {"stuck": _ladder(pack, engine, act, Response())}
    wrong = samples.pop("_wrong", None)
    if wrong:
        generic = _ladder(pack, engine, act, Response(final_answer=wrong))
        for h in generic:  # le niveau 2 du serveur parle de la réponse simulée : on le remplace
            if h["level"] == 2:
                h["text"], h["details"] = tr("offline.locate"), {}
        hints["error"] = generic
    for mis, answer in samples.items():
        ladder = _ladder(pack, engine, act, Response(final_answer=answer))
        if ladder:
            hints[mis] = ladder
    return {"code": act.id, "title": act.title, "statement": act.statement, "type": act.type,
            "input_mode": act.input_mode, "has_number_line": "number_line" in act.expected,
            "has_context": "context_answer" in act.expected, "check": kit, "hints": hints,
            "figure": act.figure.public() if act.figure else None}


def bundle(db: Session, student: m.User, crs: m.Course, pack: Pack) -> dict[str, Any]:
    pack_row = course_pack_row(db, crs)
    engine = engine_for(pack)
    capsules = [str(c) for c in db.scalars(select(m.Capsule.id).where(m.Capsule.pack_id == pack_row.id,
                                                                     m.Capsule.status == "validated"))]
    chapters = sorted({p for (p,) in db.execute(
        select(m.ChapterPack.code).join(m.CoursePack, m.CoursePack.pack_id == m.ChapterPack.id)
        .where(m.CoursePack.course_id == crs.id, m.CoursePack.status == "published"))} | {pack_row.code})
    prefetch = ["/api/auth/me", "/api/home", "/api/students/me/next", "/api/students/me/progress",
                "/api/analysis/activities", f"/api/courses/{crs.code}/chapters"]
    prefetch += [f"/api/students/me/chapters/{c}/summary?course={crs.code}" for c in chapters]
    prefetch += [f"/api/students/me/capsules/{c}" for c in capsules]
    return {
        "format": BUNDLE_FORMAT, "generated_at": datetime.now(UTC).isoformat(), "student": str(student.id),
        "course": {"code": crs.code, "label": crs.label},
        "pack": {"code": pack_row.code, "version": pack_row.version, "title": pack_row.title},
        "engine": {"id": engine.id, "version": engine.version, "light": engine.light_version},
        "activities": {a.id: activity_kit(pack, engine, a) for a in pack.activities.values() if playable(a)},
        "capsules": capsules, "prefetch": prefetch,
    }


# --------------------------------------------------------------------------- file d'envoi
def _id_of(db: Session, model, pack_id: uuid.UUID, code: str | None) -> uuid.UUID | None:
    if not code:
        return None
    return db.scalar(select(model.id).where(model.pack_id == pack_id, model.code == code))


def sync(db: Session, user: m.User, student: m.User, crs: m.Course, pack: Pack, body: dict[str, Any]) -> dict:
    """Enregistre les traces faites hors connexion, dans l'ordre où elles ont été faites, sans doublon."""
    pack_row = course_pack_row(db, crs)
    sess, _ = pick_session(sessions_of(db, crs), None)
    if sess is None:
        raise ValueError(tr("offline.noSession"))
    acts = {a.code: a.id for a in db.scalars(select(m.Activity).where(m.Activity.pack_id == pack_row.id))}
    now = datetime.now(UTC)
    results: dict[str, list[dict[str, Any]]] = {"hints": [], "events": [], "capsule_results": []}

    # Indices d'abord : ils pondèrent la réussite de l'essai auquel ils se rattachent.
    for h in sorted(body.get("hints", []), key=lambda x: x["occurred_at"]):
        if db.get(m.HintRequest, h["id"]) is not None:
            results["hints"].append({"id": str(h["id"]), "status": "duplicate"})
            continue
        if h["activity"] not in acts:
            results["hints"].append({"id": str(h["id"]), "status": "rejected",
                                     "reason": tr("offline.unknownActivity", code=h["activity"])})
            continue
        row = m.HintRequest(
            id=h["id"], student_id=student.id, course_id=crs.id, session_id=sess.id, activity_id=acts[h["activity"]],
            attempt_id=h["attempt_id"], occurred_at=now, steps=h.get("steps") or None, situation=h["situation"],
            level=h["level"], focus=h.get("focus") or "",
            ladder_id=_id_of(db, m.HintLadder, pack_row.id, h.get("ladder")),
            misconception_id=_id_of(db, m.Misconception, pack_row.id, h.get("misconception")),
            competency_id=_id_of(db, m.Competency, pack_row.id, h.get("competency")), line=h.get("line"),
            text=h["text"], details={"offline": True, "offline_at": h["occurred_at"].isoformat()})
        db.add(row)
        db.flush()
        xapi.record_hint(db, row)
        results["hints"].append({"id": str(h["id"]), "status": "created"})

    last = db.scalar(select(m.LearningEvent.occurred_at).where(m.LearningEvent.student_id == student.id)
                     .order_by(m.LearningEvent.occurred_at.desc()).limit(1))
    created: list[tuple[m.LearningEvent, dict[str, Any] | None]] = []
    for e in sorted(body.get("events", []), key=lambda x: x["occurred_at"]):
        if db.get(m.LearningEvent, e["id"]) is not None:
            results["events"].append({"id": str(e["id"]), "status": "duplicate"})
            continue
        if e["activity"] not in acts:
            results["events"].append({"id": str(e["id"]), "status": "rejected",
                                      "reason": tr("offline.unknownActivity", code=e["activity"])})
            continue
        # Même horloge que les réponses envoyées en ligne (une minute d'écart au moins) ; l'heure du téléphone est
        # gardée dans client_meta.
        at = max(now, last + timedelta(minutes=1)) if last else now
        last = at
        nl = e.get("number_line") or {}
        ev = m.LearningEvent(
            id=e["id"], student_id=student.id, course_id=crs.id, session_id=sess.id, activity_id=acts[e["activity"]],
            occurred_at=at, input_mode="figure" if e.get("figure") else "form" if e.get("fields")
            else "steps" if e.get("steps") else "final",
            steps=e.get("steps") or None, final_answer=e.get("final_answer"),
            number_line_bound=str(nl["bound"]) if nl else None, number_line_closed=nl.get("closed"),
            number_line_side=nl.get("side"), context_answer=e.get("context_answer"), boolean_answer=e.get("boolean"),
            form_answer=e.get("fields"), figure_answer=e.get("figure"),
            client_meta={"source": "offline", "submitted_by": str(user.id), "offline_at": e["occurred_at"].isoformat()}
            | ({"attempt_id": str(e["attempt_id"])} if e.get("attempt_id") else {})
            | ({"offline_verdict": e["offline"]} if e.get("offline") else {}))
        db.add(ev)
        created.append((ev, e.get("offline")))
    db.flush()

    for c in body.get("capsule_results", []):
        from app.services.capsules import record_result

        if db.get(m.CapsuleResult, c["id"]) is not None:
            results["capsule_results"].append({"id": str(c["id"]), "status": "duplicate"})
            continue
        cap = db.get(m.Capsule, c["capsule"])
        if cap is None or cap.pack_id != pack_row.id or cap.status != "validated":
            results["capsule_results"].append({"id": str(c["id"]), "status": "rejected"})
            continue
        try:
            record_result(db, cap, student, crs, c["payload"], row_id=c["id"])
        except ValueError as exc:
            results["capsule_results"].append({"id": str(c["id"]), "status": "rejected", "reason": str(exc)})
            continue
        results["capsule_results"].append({"id": str(c["id"]), "status": "created"})

    if created or any(r["status"] == "created" for r in results["hints"] + results["capsule_results"]):
        recompute_student(db, student.id, crs.id, pack)
    for ev, verdict in created:
        xapi.record_event(db, ev)
        ra = db.scalar(select(m.ResponseAnalysis).where(m.ResponseAnalysis.event_id == ev.id))
        server = {"correct": ra.correct if ra else None,
                  "misconception": db.scalar(select(m.Misconception.code).where(
                      m.Misconception.id == ra.misconception_id)) if ra and ra.misconception_id else None}
        offline = verdict or {}
        # Écart : verdict différent, ou erreur type reconnue par le téléphone mais pas la même sur le serveur.
        diverged = offline.get("correct") is not None and (
            offline.get("correct") != server["correct"]
            or bool(offline.get("misconception")) and offline.get("misconception") != server["misconception"])
        if diverged:
            db.add(m.AuditLog(actor=f"user:{user.username}", action="offline.divergence",
                              object_type="learning_event", object_id=ev.id,
                              details={"offline": offline, "server": server}))
        results["events"].append({"id": str(ev.id), "status": "created", "correct": server["correct"],
                                  "misconception": server["misconception"], "diverged": diverged})
    n = {k: sum(1 for r in v if r["status"] == "created") for k, v in results.items()}
    if any(n.values()):
        db.add(m.AuditLog(actor=f"user:{user.username}", action="offline.sync", object_type="app_user",
                          object_id=student.id, details=n))
    db.commit()
    return results
