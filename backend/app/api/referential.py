"""Module 3 — Référentiel pédagogique vivant."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import load_pack_cached
from app.auth.deps import current_user, require_roles
from app.core.tutor import topo_rank
from app.db import get_db
from app.i18n.messages import tr

router = APIRouter(prefix="/api/packs", tags=["référentiel"])


def _pack_row(db: Session, code: str) -> m.ChapterPack:
    p = db.scalar(select(m.ChapterPack).where(m.ChapterPack.code == code))
    if p is None:
        raise HTTPException(404, f"Pack inconnu : {code}")
    return p


def _meta(db: Session, pack_row: m.ChapterPack) -> dict[str, dict]:
    """Statut de validation, provenance et version de chaque objet de contenu, par code."""
    out: dict[str, dict] = {}
    sources: dict = {}
    for src, res, chunk in db.execute(
            select(m.ReferentialSource, m.Resource, m.ResourceChunk)
            .join(m.Resource, m.Resource.id == m.ReferentialSource.resource_id)
            .outerjoin(m.ResourceChunk, m.ResourceChunk.id == m.ReferentialSource.chunk_id)
            .where(m.Resource.pack_id == pack_row.id)):
        sources.setdefault(src.object_id, []).append({
            "resource_id": str(res.id), "resource": res.title, "resource_version": res.version,
            "course_id": str(res.course_id) if res.course_id else None,
            "anchor": chunk.anchor if chunk else None, "quote": src.quote})
    for model in (m.Concept, m.Competency, m.Prerequisite, m.Misconception, m.Intervention, m.Activity, m.Assessment):
        for r in db.scalars(select(model).where(model.pack_id == pack_row.id)):
            out[r.code] = {"validation_status": r.validation_status, "provenance_type": r.provenance_type,
                           "provenance_ref": r.provenance_ref, "version": r.version,
                           "sources": sources.get(r.id, [])}
    return out


@router.get("")
def list_packs(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    return [{"code": p.code, "version": p.version, "title": p.title, "discipline": p.discipline, "level": p.level,
             "domain_engine": p.domain_engine, "validation_status": p.validation_status, "loaded_at": p.loaded_at}
            for p in db.scalars(select(m.ChapterPack).order_by(m.ChapterPack.code))]


@router.get("/{pack_code}/referential")
def referential(pack_code: str, db: Session = Depends(get_db),
                user: m.User = Depends(require_roles("teacher", "admin"))):
    pack_row = _pack_row(db, pack_code)
    pack = load_pack_cached(db, pack_row)
    meta = _meta(db, pack_row)
    rank = topo_rank(pack)
    items = pack.items

    def acts_for(c: str) -> list[dict]:
        return [{"code": a.id, "title": a.title, "statement": a.statement, "role": a.role,
                 "link": next(x.role for x in a.competencies if x.id == c), "discriminates": a.discriminates}
                for a in pack.activities.values() if any(x.id == c for x in a.competencies)]

    competencies = []
    for c in pack.competencies.values():
        acts = acts_for(c.id)
        miscs = [x.id for x in pack.misconceptions.values() if c.id in x.competencies]
        competencies.append({
            "code": c.id, "label": c.label, "description": c.description, "criteria": c.observable_criteria,
            "requires": c.requires, "prerequisites": c.prerequisites, "concepts": c.concepts, "depth": rank[c.id],
            "misconceptions": miscs,
            "interventions": sorted({i for x in miscs for i in pack.misconceptions[x].interventions}),
            "activities": acts,
            "assessment_items": [{"code": it.id, "statement": it.statement, "points": it.points}
                                 for it in items.values() if any(x.id == c.id for x in it.competencies)],
            "coverage": {
                "activities": len(acts),
                "discriminating": sum(1 for a in acts if a.get("role") == "discriminating"),
                "verification": sum(1 for a in acts if a.get("role") == "verification"),
                "assessed": any(any(x.id == c.id for x in it.competencies) for it in items.values()),
            },
            **meta.get(c.id, {}),
        })
    return {
        "pack": {"code": pack_row.code, "version": pack_row.version, "title": pack_row.title,
                 "level": pack_row.level, "domain_engine": pack_row.domain_engine,
                 "validation_status": pack_row.validation_status},
        "competencies": competencies,
        "concepts": [{"code": k.id, "label": k.label, "definition": k.definition, **meta.get(k.id, {})}
                     for k in pack.concepts.values()],
        "concept_relations": [{"from": r.from_, "to": r.to, "type": r.type} for r in pack.concept_relations],
        "prerequisites": [{"code": p.id, "label": p.label, "description": p.description, "indicators": p.indicators,
                           **meta.get(p.id, {})} for p in pack.prerequisites.values()],
        "misconceptions": [{"code": x.id, "label": x.label, "description": x.description,
                            "likely_cause": x.likely_cause, "example": x.example, "competencies": x.competencies,
                            "detectors": [d.model_dump(exclude_none=True) for d in x.detectors],
                            "interventions": x.interventions,
                            "discriminated_by": [a.id for a in pack.activities.values() if x.id in a.discriminates],
                            **meta.get(x.id, {})} for x in pack.misconceptions.values()],
        "interventions": [{"code": i.id, "label": i.label, "kind": i.kind, "targets": i.targets,
                           "priority": i.priority, "duration_min": i.duration_min, "explanation": i.explanation,
                           "activities": i.activities, "verification": i.verification, "success_rule": i.success_rule,
                           **meta.get(i.id, {})} for i in pack.interventions.values()],
        "activities": [{"code": a.id, "title": a.title, "type": a.type, "statement": a.statement, "role": a.role,
                        "difficulty": a.difficulty, "input_mode": a.input_mode,
                        "competencies": [x.model_dump() for x in a.competencies], "discriminates": a.discriminates,
                        "worked_solution": a.worked_solution, **meta.get(a.id, {})}
                       for a in list(pack.activities.values()) + list(items.values())],
        "assessments": [{"code": a.id, "title": a.title, "duration_min": a.duration_min,
                         "total_points": a.total_points, "items": [it.id for it in a.items]}
                        for a in pack.assessments.values()],
    }


# --------------------------------------------------------------------------- reformulations préparées par l'IA
class _FieldLabel(dict):
    def __getitem__(self, field: str) -> str:
        return tr(f"field.{field}")

    def get(self, field, default=None):
        return self[field] if field in self else default


FIELD_LABEL = _FieldLabel.fromkeys(("nudge", "nudge_error", "rule"))


@router.get("/{pack_code}/rephrasings")
def list_rephrasings(pack_code: str, status: str | None = None, db: Session = Depends(get_db),
                     user: m.User = Depends(require_roles("teacher", "admin"))):
    """Reformulations d'indices préparées à froid par le LLM, à valider par l'enseignant."""
    pack_row = _pack_row(db, pack_code)
    q = select(m.PreparedRephrasing, m.HintLadder, m.LlmCall).join(
        m.HintLadder, m.HintLadder.id == m.PreparedRephrasing.ladder_id).outerjoin(
        m.LlmCall, m.LlmCall.id == m.PreparedRephrasing.llm_call_id).where(
        m.PreparedRephrasing.pack_id == pack_row.id).order_by(m.HintLadder.code, m.PreparedRephrasing.field,
                                                              m.PreparedRephrasing.created_at)
    if status:
        q = q.where(m.PreparedRephrasing.status == status)
    pack = load_pack_cached(db, pack_row)
    out = []
    for r, ladder, call in db.execute(q):
        h = pack.hints.get(ladder.code)
        target = (h.misconception or h.competency) if h else None
        out.append({"id": str(r.id), "ladder": ladder.code, "target": target, "field": r.field,
                    "field_label": FIELD_LABEL[r.field], "source_text": r.source_text, "text": r.text,
                    "sources": r.sources or [], "status": r.status, "guard": r.guard,
                    "current": bool(h and (getattr(h, r.field, None) or "").strip() == r.source_text),
                    "model": call.model if call else None, "created_at": r.created_at,
                    "decided_at": r.decided_at})
    counts = {k: sum(1 for x in out if x["status"] == k) for k in ("proposed", "validated", "rejected")}
    return {"pack": pack_row.code, "counts": counts, "items": out}


class RephrasingDecision(BaseModel):
    decision: Literal["validate", "modify", "reject"]
    text: str | None = None


@router.post("/{pack_code}/rephrasings/{item_id}/decision")
def decide_rephrasing(pack_code: str, item_id: uuid.UUID, body: RephrasingDecision, db: Session = Depends(get_db),
                      user: m.User = Depends(require_roles("teacher", "admin"))):
    from app.services.rephrasing import decide

    pack_row = _pack_row(db, pack_code)
    row = db.get(m.PreparedRephrasing, item_id)
    if row is None or row.pack_id != pack_row.id:
        raise HTTPException(404, "Reformulation inconnue")
    try:
        decide(db, row, user, body.decision, body.text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"id": str(row.id), "status": row.status, "text": row.text}
