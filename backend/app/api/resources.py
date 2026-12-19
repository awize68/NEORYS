"""Module 2 — Analyse des ressources pédagogiques : import, extraction IA, validation enseignante."""
from __future__ import annotations

import uuid
from collections import Counter
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import get_course
from app.auth.deps import can_access_course, require_roles
from app.config import get_settings
from app.db import get_db, session_factory
from app.llm.prompts import PROMPTS
from app.llm.provider import LlmService, get_provider
from app.services import extraction as ex
from app.services import plans
from app.services.documents import DocumentUnreadable

router = APIRouter(tags=["ressources"])
teacher = require_roles("teacher", "admin")


def _course(db: Session, user: m.User, code: str) -> m.Course:
    course = get_course(db, code)
    if not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    return course


def _resource(db: Session, course: m.Course, rid: str) -> m.Resource:
    try:
        res = db.get(m.Resource, uuid.UUID(rid))
    except ValueError:
        res = None
    if res is None or course.id not in {c.id for c in plans.resource_classes(db, res)}:
        raise HTTPException(404, "Ressource inconnue")
    return res


def _resource_out(db: Session, res: m.Resource) -> dict:
    counts = Counter(db.scalars(select(m.ExtractedItem.status).where(m.ExtractedItem.resource_id == res.id)))
    run = ex.latest_run(db, res)
    return {"id": str(res.id), "code": res.code, "title": res.title, "filename": res.original_filename,
            "mime_type": res.mime_type, "version": res.version, "lineage_id": str(res.lineage_id),
            "size_bytes": res.size_bytes, "uploaded_at": res.uploaded_at, "status": res.processing_status,
            "error": res.error_message, "items": dict(counts), "student_visible": res.student_visible,
            "classes": [{"code": c.code, "label": _class_label(db, c)} for c in plans.resource_classes(db, res)],
            "last_run": _run_out(run) if run else None}


def _class_label(db: Session, c: m.Course) -> str:
    g = db.get(m.Group, c.group_id) if c.group_id else None
    return g.label if g else c.label


def _plan_classes(db: Session, user: m.User, course: m.Course) -> list[m.Course]:
    """Classes de la progression que cet enseignant gère (pour « Pour quelles classes ? »)."""
    plan = plans.ensure_plan(db, course)
    return [c for c in plans.plan_courses(db, plan) if c.id == course.id or can_access_course(db, user, c)]


def _run_out(run: m.ExtractionRun) -> dict:
    return {"id": str(run.id), "status": run.status, "provider": run.provider, "model": run.model,
            "prompt": f"{run.prompt_id}@v{run.prompt_version}", "items": run.item_count, "error": run.error,
            "strategy": "focused" if run.prompt_id == ex.FOCUSED_ID else "single",
            "steps_done": run.steps_done, "steps_total": run.steps_total,
            "started_at": run.created_at, "finished_at": run.finished_at,
            "llm_call": str(run.llm_call_id) if run.llm_call_id else None}


def _item_out(it: m.ExtractedItem, catalog: dict) -> dict:
    match = catalog.get(it.match_code) if it.match_code else None
    return {"id": str(it.id), "order": it.order, "kind": it.kind, "label": it.label, "content": it.content,
            "rationale": it.rationale, "status": it.status, "edited": it.edited, "original": it.original,
            "provenance_type": "ai",
            "source": {"anchor": it.source_anchor, "quote": it.source_quote, "start": it.source_start,
                       "end": it.source_end, "sourced": it.sourced},
            "match": {"code": it.match_code, "method": it.match_method, "score": it.match_score,
                      "label": match["label"] if match else None,
                      "status": match["status"] if match else None} if it.match_code else None,
            "target_table": ex.KIND_TARGET[it.kind].__tablename__ if it.kind in ex.KIND_TARGET else None,
            "merged": {"table": it.merged_object_type, "code": it.merged_code} if it.status == "validated" else None,
            "decided_at": it.decided_at}


# --------------------------------------------------------------------------- liste et import
def _llm_info() -> dict:
    s = get_settings()
    p = s.llm_provider.strip().lower()
    model = {"anthropic": s.anthropic_model, "ollama": s.ollama_model, "openai_compat": s.openai_compat_model}.get(p)
    return {"provider": "offline" if p == "replay" else p, "model": model or None,
            "local": p == "ollama"}


@router.get("/api/courses/{course_code}/resources")
def list_resources(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    course = _course(db, user, course_code)
    rows = db.scalars(select(m.Resource).where(plans.resources_of(course))
                      .order_by(m.Resource.uploaded_at.desc()))
    classes = _plan_classes(db, user, course)
    out = {"course": {"code": course.code, "label": course.label},
           "classes": [{"code": c.code, "label": _class_label(db, c)} for c in classes],
           "llm": _llm_info(),
           "resources": [_resource_out(db, r) for r in rows]}
    db.commit()
    return out


@router.post("/api/courses/{course_code}/resources", status_code=201)
async def upload_resource(course_code: str, background: BackgroundTasks, file: UploadFile = File(...),
                          title: str | None = Form(None), classes: str | None = Form(None),
                          db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    """Dépose un document une fois, pour les classes choisies (« Pour quelles classes ? ») ; par défaut toutes les
    classes de la progression de l'enseignant pour ce niveau et cette matière."""
    course = _course(db, user, course_code)
    targets = _targets(db, user, course, classes.split(",") if classes else None)
    data = await file.read()
    try:
        result = ex.import_resource(db, course, file.filename or "document", data, user, title=title)
    except DocumentUnreadable as exc:
        raise HTTPException(422, str(exc)) from exc
    plans.share_resource(db, result.resource, targets)
    db.commit()
    if result.created and result.resource.processing_status != "failed":
        background.add_task(_index_job, result.resource.id)
    return {"created": result.created, "resource": _resource_out(db, result.resource)}


def _targets(db: Session, user: m.User, course: m.Course, codes: list[str] | None) -> list[m.Course]:
    allowed = _plan_classes(db, user, course)
    if codes is None:
        return allowed
    chosen = [c for c in allowed if c.code in {x.strip() for x in codes if x.strip()}]
    if not chosen or len(chosen) != len({x.strip() for x in codes if x.strip()}):
        raise HTTPException(422, "Choisissez au moins une de vos classes de ce niveau")
    return chosen


class ClassesIn(BaseModel):
    classes: list[str]


@router.put("/api/courses/{course_code}/resources/{resource_id}/classes")
def set_resource_classes(course_code: str, resource_id: str, body: ClassesIn, db: Session = Depends(get_db),
                         user: m.User = Depends(teacher)):
    """Change les classes servies par un document (sans le copier)."""
    course = _course(db, user, course_code)
    res = _resource(db, course, resource_id)
    plans.share_resource(db, res, _targets(db, user, course, body.classes))
    db.commit()
    return _resource_out(db, res)


class StudentsIn(BaseModel):
    visible: bool


@router.put("/api/courses/{course_code}/resources/{resource_id}/students")
def set_resource_students(course_code: str, resource_id: str, body: StudentsIn, db: Session = Depends(get_db),
                          user: m.User = Depends(teacher)):
    """Montre (ou cache) ce document aux élèves, dans leur dossier « Cours ». Vaut pour toutes ses versions."""
    res = _resource(db, _course(db, user, course_code), resource_id)
    for r in db.scalars(select(m.Resource).where(m.Resource.lineage_id == res.lineage_id)) if res.lineage_id else [res]:
        r.student_visible = body.visible
    db.commit()
    return _resource_out(db, res)


def _index_job(resource_id: uuid.UUID) -> None:
    """Tâche de fond : plongements des passages (RAG). Une panne du modèle est journalisée, sans effet sur
    l'import ; `python -m app.cli index-resources` rattrape plus tard."""
    from app.ai.embeddings import get_embedder
    from app.services.indexing import try_index_resource

    with session_factory()() as db:
        res = db.get(m.Resource, resource_id)
        if res is not None:
            try_index_resource(db, res, get_embedder())
            db.commit()


# --------------------------------------------------------------------------- détail
@router.get("/api/courses/{course_code}/resources/{resource_id}")
def resource_detail(course_code: str, resource_id: str, db: Session = Depends(get_db),
                    user: m.User = Depends(teacher)):
    course = _course(db, user, course_code)
    res = _resource(db, course, resource_id)
    catalog = ex.referential_catalog(db, res.pack_id)
    run = ex.latest_run(db, res)
    items = list(db.scalars(select(m.ExtractedItem).where(m.ExtractedItem.resource_id == res.id)
                            .order_by(m.ExtractedItem.created_at, m.ExtractedItem.order)))
    versions = db.scalars(select(m.Resource).where(m.Resource.lineage_id == res.lineage_id)
                          .order_by(m.Resource.version))
    return {
        "resource": _resource_out(db, res),
        "versions": [{"id": str(v.id), "version": v.version, "uploaded_at": v.uploaded_at,
                      "status": v.processing_status} for v in versions],
        "chunks": [{"anchor": c.anchor, "kind": c.kind, "text": c.text, "locator": c.locator}
                   for c in ex.chunks_of(db, res)],
        "runs": [_run_out(r) for r in db.scalars(select(m.ExtractionRun).where(
            m.ExtractionRun.resource_id == res.id).order_by(m.ExtractionRun.created_at))],
        "current_run": str(run.id) if run else None,
        "items": [_item_out(i, catalog) for i in items],
        "catalog": [{"code": c, "table": v["table"], "label": v["label"], "status": v["status"]}
                    for c, v in catalog.items()],
        "prompt": {"id": ex.PROMPT_ID, "version": PROMPTS[ex.PROMPT_ID].version},
    }


@router.get("/api/courses/{course_code}/resources/{resource_id}/file")
def resource_file(course_code: str, resource_id: str, db: Session = Depends(get_db),
                  user: m.User = Depends(teacher)):
    res = _resource(db, _course(db, user, course_code), resource_id)
    try:
        data = ex.resource_bytes(res)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Fichier original indisponible") from exc
    return Response(data, media_type=res.mime_type,
                    headers={"Content-Disposition": f'attachment; filename="{res.original_filename}"'})


# --------------------------------------------------------------------------- extraction
def _run_extraction_job(resource_id: uuid.UUID, user_id: uuid.UUID | None, force: bool) -> None:
    """Tâche de fond : sa propre session ; l'état de la ressource (`extracting`, `extracted`, `failed`) fait foi."""
    with session_factory()() as db:
        res = db.get(m.Resource, resource_id)
        user = db.get(m.User, user_id) if user_id else None
        try:
            # validation après chaque appel au modèle : l'interface suit l'avancement (extraction locale lente)
            ex.extract_resource(db, res, LlmService(get_provider(), db), user, force=force, on_progress=db.commit)
            db.commit()
        except Exception as exc:  # noqa: BLE001  ne jamais laisser une ressource bloquée en « extraction »
            db.rollback()
            res = db.get(m.Resource, resource_id)
            res.processing_status, res.error_message = "failed", f"Extraction interrompue : {exc}"
            db.commit()


@router.post("/api/courses/{course_code}/resources/{resource_id}/extract", status_code=202)
def start_extraction(course_code: str, resource_id: str, background: BackgroundTasks,
                     force: bool = Query(False), db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    res = _resource(db, _course(db, user, course_code), resource_id)
    if res.processing_status == "extracting":
        raise HTTPException(409, "Extraction déjà en cours")
    if not ex.chunks_of(db, res):
        raise HTTPException(409, "Document illisible : rien à extraire")
    if res.processing_status in ("extracted", "validated") and not force:
        return {"started": False, "resource": _resource_out(db, res)}
    res.processing_status, res.error_message = "extracting", None
    db.commit()
    background.add_task(_run_extraction_job, res.id, user.id, force)
    return {"started": True, "resource": _resource_out(db, res)}


# --------------------------------------------------------------------------- décision enseignante
class DecisionIn(BaseModel):
    decision: Literal["validate", "modify", "reject", "to_review"]
    label: str | None = None
    content: str | None = None
    kind: str | None = None
    target_code: str | None = None
    as_new: bool = False
    confirm_unsourced: bool = False
    comment: str | None = None


@router.post("/api/extracted-items/{item_id}/decision")
def decide(item_id: str, body: DecisionIn, db: Session = Depends(get_db), user: m.User = Depends(teacher)):
    try:
        it = db.get(m.ExtractedItem, uuid.UUID(item_id))
    except ValueError:
        it = None
    if it is None:
        raise HTTPException(404, "Élément inconnu")
    res = db.get(m.Resource, it.resource_id)
    course = db.get(m.Course, res.course_id) if res.course_id else None
    if course is None or not can_access_course(db, user, course):
        raise HTTPException(403, "Ce cours n'est pas le vôtre")
    try:
        ex.decide_item(db, it, body.decision, user, label=body.label, content=body.content, kind=body.kind,
                       target_code=body.target_code, as_new=body.as_new, confirm_unsourced=body.confirm_unsourced,
                       comment=body.comment)
    except ex.DecisionRefused as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"item": _item_out(it, ex.referential_catalog(db, res.pack_id)), "resource": _resource_out(db, res)}
