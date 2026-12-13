from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import require_roles
from app.config import get_settings
from app.db import get_db
from app.packs.loader import load_pack
from app.packs.yaml_source import PackInvalid
from app.services.seed import reset_demo

router = APIRouter(prefix="/api/admin", tags=["administration"])


@router.post("/reset-demo")
def reset(db: Session = Depends(get_db), user: m.User = Depends(require_roles("admin"))):
    if not get_settings().demo_mode:
        raise HTTPException(403, "Réinitialisation désactivée hors mode démonstration")
    report = reset_demo(db)
    return {"ok": True, "summary": report.summary()}


@router.post("/packs/reload")
def reload_pack(db: Session = Depends(get_db), user: m.User = Depends(require_roles("admin"))):
    """Recharge le pack depuis ses fichiers YAML (nouvelles versions, objets absents -> à réviser)."""
    try:
        report = load_pack(db, get_settings().pack_dir)
    except PackInvalid as exc:
        raise HTTPException(422, {"message": "Pack rejeté", "errors": exc.errors}) from exc
    db.commit()
    return {"ok": True, "summary": report.summary()}


@router.get("/audit")
def audit(db: Session = Depends(get_db), user: m.User = Depends(require_roles("admin", "teacher"))):
    rows = db.scalars(select(m.AuditLog).order_by(m.AuditLog.at.desc()).limit(200))
    return [{"at": r.at, "actor": r.actor, "action": r.action, "object_type": r.object_type, "details": r.details}
            for r in rows]


@router.get("/llm-calls")
def llm_calls(db: Session = Depends(get_db), user: m.User = Depends(require_roles("admin"))):
    rows = db.scalars(select(m.LlmCall).order_by(m.LlmCall.at.desc()).limit(200))
    return [{"at": r.at, "provider": r.provider, "model": r.model, "prompt": f"{r.prompt_id}@v{r.prompt_version}",
             "schema_valid": r.schema_valid, "latency_ms": r.latency_ms, "error": r.error} for r in rows]
