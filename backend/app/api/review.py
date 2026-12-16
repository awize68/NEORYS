"""File « À valider » : tout ce que l'IA propose à l'enseignant d'un cours, au même endroit.

L'IA propose, l'enseignant valide. Cette file ne change pas la règle, elle change le geste :
  - « prêt à valider en lot » : propositions sourcées (citation retrouvée dans le document), qui se
    rattachent à un objet existant du référentiel ou qui ne sont que des annotations de la ressource
    (méthode, exemple, exercice) ; reformulations d'indices passées par le garde-fou et dont l'indice
    d'origine n'a pas changé. L'enseignant les relit dans la liste, décoche ce qu'il veut écarter et
    valide d'un geste ;
  - « à revoir une par une » : tout ce qui change la structure du référentiel (nouvel objet), ce qui
    n'est pas sourcé, ce qu'il a mis de côté (« plus tard »), une reformulation dont l'indice a changé ;
    les capsules interactives, toujours, parcourues dans le lecteur avant d'être validées.

La validation en lot passe par les mêmes fonctions que la validation unitaire (fusion, traçabilité,
journal) ; le serveur revérifie chaque élément et refuse ce qui n'est pas « prêt à valider en lot ».
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.capsules import capsule_out
from app.api.common import course_pack_row, get_course, load_pack_cached
from app.api.referential import FIELD_LABEL
from app.auth.deps import can_access_course, require_roles
from app.db import get_db
from app.services import extraction as ex
from app.services import plans
from app.services import rephrasing as rp

router = APIRouter(prefix="/api/courses/{course_code}/review-queue", tags=["à valider"])
teacher = require_roles("teacher", "admin")

BATCH_COMMENT = "validation en lot depuis la file « À valider »"


def _course(db: Session, user: m.User, code: str) -> m.Course:
    course = get_course(db, code)
    if not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    return course


def _item_review(it: m.ExtractedItem, catalog: dict[str, dict[str, Any]]) -> tuple[bool, str | None]:
    """(prêt pour le lot ?, raison sinon)."""
    if it.status == "to_review":
        return False, "mis de côté pour plus tard"
    if not it.sourced:
        return False, "citation introuvable dans le document"
    target = ex.KIND_TARGET.get(it.kind)
    if target is None:
        return True, None
    if it.match_code and it.match_code in catalog and catalog[it.match_code]["table"] == target.__tablename__:
        return True, None
    return False, "créerait un nouvel objet dans le référentiel"


def _pending_items(db: Session, course: m.Course) -> list[tuple[m.ExtractedItem, m.Resource]]:
    return list(db.execute(
        select(m.ExtractedItem, m.Resource).join(m.Resource, m.Resource.id == m.ExtractedItem.resource_id)
        .where(plans.resources_of(course), m.ExtractedItem.status.in_(("proposed", "to_review")))
        .order_by(m.Resource.uploaded_at, m.ExtractedItem.order)).tuples())


def _pending_rephrasings(db: Session, pack_row: m.ChapterPack) -> list[tuple[m.PreparedRephrasing, m.HintLadder]]:
    return list(db.execute(
        select(m.PreparedRephrasing, m.HintLadder).join(m.HintLadder, m.HintLadder.id == m.PreparedRephrasing.ladder_id)
        .where(m.PreparedRephrasing.pack_id == pack_row.id, m.PreparedRephrasing.status == "proposed")
        .order_by(m.HintLadder.code, m.PreparedRephrasing.field)).tuples())


def _rephrasing_review(r: m.PreparedRephrasing, pack, ladder: m.HintLadder) -> tuple[bool, str | None]:
    h = pack.hints.get(ladder.code)
    if not (h and (getattr(h, r.field, None) or "").strip() == r.source_text):
        return False, "l'indice d'origine a changé depuis"
    if r.guard:
        return False, f"écartée par le garde-fou : {r.guard}"
    return True, None


@router.get("")
def review_queue(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    course = _course(db, user, course_code)
    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    catalogs: dict[uuid.UUID, dict] = {}
    items = []
    for it, res in _pending_items(db, course):
        cat = catalogs.setdefault(res.pack_id, ex.referential_catalog(db, res.pack_id))
        ok, why = _item_review(it, cat)
        match = cat.get(it.match_code) if it.match_code else None
        items.append({
            "id": str(it.id), "type": "extracted_item", "kind": it.kind, "label": it.label, "content": it.content,
            "status": it.status, "batch": ok, "reason": why,
            "resource": {"id": str(res.id), "title": res.title},
            "source": {"anchor": it.source_anchor, "quote": it.source_quote, "sourced": it.sourced},
            "match": {"code": it.match_code, "label": match["label"]} if match else None})
    rephrasings = []
    for r, ladder in _pending_rephrasings(db, pack_row):
        ok, why = _rephrasing_review(r, pack, ladder)
        h = pack.hints.get(ladder.code)
        rephrasings.append({
            "id": str(r.id), "type": "rephrasing", "ladder": ladder.code,
            "target": (h.misconception or h.competency) if h else None,
            "field_label": FIELD_LABEL.get(r.field, r.field), "source_text": r.source_text, "text": r.text,
            "batch": ok, "reason": why})
    # Capsules : toujours une par une, dans le lecteur (c'est ce que l'élève verra, mot pour mot)
    caps = [capsule_out(db, c, pack) | {"type": "capsule", "batch": False,
                                        "reason": "à parcourir dans le lecteur avant de valider"}
            for c in db.scalars(select(m.Capsule).where(m.Capsule.pack_id == pack_row.id,
                                                        m.Capsule.status == "proposed")
                                .order_by(m.Capsule.target_code))]
    every = items + rephrasings + caps
    return {"course": {"code": course.code, "label": course.label}, "pack": pack_row.code,
            "counts": {"total": len(every), "batch": sum(1 for x in every if x["batch"]),
                       "individual": sum(1 for x in every if not x["batch"])},
            "items": items, "rephrasings": rephrasings, "capsules": caps}


class BatchIn(BaseModel):
    extracted_items: list[uuid.UUID] = Field(default_factory=list)
    rephrasings: list[uuid.UUID] = Field(default_factory=list)


@router.post("/validate")
def validate_batch(course_code: str, body: BatchIn, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    """Valide d'un geste les éléments cochés par l'enseignant. Tout ou rien : si un seul élément n'est pas
    « prêt à valider en lot », rien n'est validé et la réponse dit lequel."""
    course = _course(db, user, course_code)
    pack_row = course_pack_row(db, course)
    pack = load_pack_cached(db, pack_row)
    if not body.extracted_items and not body.rephrasings:
        raise HTTPException(422, "Aucun élément sélectionné")

    pending = {it.id: (it, res) for it, res in _pending_items(db, course)}
    catalogs: dict[uuid.UUID, dict] = {}
    todo_items = []
    for iid in dict.fromkeys(body.extracted_items):
        if iid not in pending:
            raise HTTPException(409, f"Élément {iid} : déjà traité ou hors de ce cours")
        it, res = pending[iid]
        ok, why = _item_review(it, catalogs.setdefault(res.pack_id, ex.referential_catalog(db, res.pack_id)))
        if not ok:
            raise HTTPException(409, f"« {it.label} » est à revoir un par un : {why}")
        todo_items.append(it)
    reph = {r.id: (r, ladder) for r, ladder in _pending_rephrasings(db, pack_row)}
    todo_reph = []
    for rid in dict.fromkeys(body.rephrasings):
        if rid not in reph:
            raise HTTPException(409, f"Reformulation {rid} : déjà traitée ou hors de ce chapitre")
        r, ladder = reph[rid]
        ok, why = _rephrasing_review(r, pack, ladder)
        if not ok:
            raise HTTPException(409, f"Reformulation {ladder.code} à revoir une par une : {why}")
        todo_reph.append(r)

    try:
        for it in todo_items:
            ex.decide_item(db, it, "validate", user, comment=BATCH_COMMENT)
    except ex.DecisionRefused as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    for r in todo_reph:
        rp.decide(db, r, user, "validate")
    db.add(m.AuditLog(actor=f"user:{user.username}", action="review_queue.validate_batch", object_type="course",
                      object_id=course.id, details={"extracted_items": [str(i.id) for i in todo_items],
                                                    "rephrasings": [str(r.id) for r in todo_reph]}))
    db.commit()
    return {"validated": {"extracted_items": len(todo_items), "rephrasings": len(todo_reph)}}
