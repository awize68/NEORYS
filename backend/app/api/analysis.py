"""Analyse d'une réponse sans l'enregistrer : montre le moteur déterministe en direct (enseignant).

L'analyse complète donne la solution attendue et le nom de l'erreur type : elle est réservée aux
enseignants. Pendant qu'il s'exerce, l'élève passe par le tuteur (app/api/tutor.py), qui vérifie
chaque ligne sans donner la solution et propose des indices progressifs.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import load_pack_cached
from app.auth.deps import current_user, require_roles
from app.config import get_settings
from app.core.evidence import evidences_for
from app.core.recommender import playable
from app.db import get_db
from app.domain_engines import Response, get_engine

router = APIRouter(prefix="/api/analysis", tags=["analyse"])


class PreviewIn(BaseModel):
    pack: str | None = None
    activity: str
    steps: list[str] | None = None
    final_answer: str | None = None
    number_line: dict[str, Any] | None = None
    context_answer: int | None = None
    boolean: bool | None = None
    fields: dict[str, str] | None = None


@router.post("/preview")
def preview(body: PreviewIn, db: Session = Depends(get_db), user: m.User = Depends(require_roles("teacher", "admin"))):
    code = body.pack or get_settings().default_pack
    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
    if pack_row is None:
        raise HTTPException(404, f"Pack inconnu : {code}")
    pack = load_pack_cached(db, pack_row)
    try:
        act = pack.activity_or_item(body.activity)
    except KeyError as exc:
        raise HTTPException(404, f"Activité inconnue : {body.activity}") from exc
    engine = get_engine(pack.manifest.domain_engine.id)
    resp = Response(steps=[s for s in (body.steps or []) if s.strip()], final_answer=body.final_answer,
                    number_line=body.number_line, context_answer=body.context_answer, boolean=body.boolean,
                    fields=body.fields)
    a = engine.analyze(act, resp, pack.misconceptions_for(act))
    mis = pack.misconceptions.get(a.misconception) if a.misconception else None
    evs = evidences_for("preview", None, act, a, pack.misconceptions, pack.policy) if a.message is None else []
    return {
        "activity": {"code": act.id, "statement": act.statement, "type": act.type, "role": act.role},
        "engine": f"{engine.id}@{engine.version}",
        "analysis": a.as_dict(),
        "misconception": None if mis is None else {
            "code": mis.id, "label": mis.label, "description": mis.description, "likely_cause": mis.likely_cause,
            "interventions": [{"code": i, "label": pack.interventions[i].label} for i in mis.interventions]},
        "evidence": [{"competency": e.competency, "polarity": e.polarity, "weight": e.weight, "kind": e.kind}
                     for e in evs],
    }


@router.get("/activities")
def activities(pack: str | None = None, db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    """Activités disponibles pour l'essai, avec un exemple de réponse fautive connue."""
    code = pack or get_settings().default_pack
    pack_row = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
    if pack_row is None:
        raise HTTPException(404, f"Pack inconnu : {code}")
    p = load_pack_cached(db, pack_row)
    teacher = user.role != "student"  # l'élève ne reçoit jamais le corrigé
    return [{"code": a.id, "title": a.title, "statement": a.statement, "type": a.type, "role": a.role,
             "input_mode": a.input_mode, "relation": a.math.get("relation"),
             "worked_solution": a.worked_solution if teacher else [],
             "has_number_line": "number_line" in a.expected, "has_context": "context_answer" in a.expected}
            for a in p.activities.values() if playable(a)]
