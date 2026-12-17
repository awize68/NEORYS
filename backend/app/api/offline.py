"""Hors connexion (lot S5) : paquet du chapitre pour le téléphone et file d'envoi rejouable sans doublon.

Voir app/services/offline.py et docs/18-hors-connexion.md.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models as m
from app.api.common import course_pack_row
from app.api.students import _resolve
from app.api.tutor import load_pack_cached
from app.auth.deps import require_roles
from app.db import get_db
from app.services import offline

router = APIRouter(prefix="/api/offline", tags=["hors connexion"])


@router.get("/bundle")
def bundle(db: Session = Depends(get_db), user: m.User = Depends(require_roles("student"))):
    """Chapitre à garder sur le téléphone : exercices, kit du moteur léger, échelles d'indices, adresses à garder."""
    student, crs = _resolve(db, user, "me", None)
    pack = load_pack_cached(db, course_pack_row(db, crs))
    out = offline.bundle(db, student, crs, pack)
    db.commit()
    return out


class OfflineVerdict(BaseModel):
    correct: bool | None = None
    misconception: str | None = None
    engine: str | None = None


class OfflineEvent(BaseModel):
    id: uuid.UUID = Field(description="Identifiant créé sur le téléphone : un renvoi ne crée pas de doublon")
    occurred_at: datetime
    activity: str
    steps: list[str] | None = None
    final_answer: str | None = None
    number_line: dict[str, Any] | None = None
    context_answer: int | None = None
    boolean: bool | None = None
    fields: dict[str, str] | None = None
    figure: dict[str, Any] | None = None
    attempt_id: uuid.UUID | None = None
    offline: OfflineVerdict | None = Field(None, description="Correction provisoire du moteur léger")


class OfflineHint(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    attempt_id: uuid.UUID
    activity: str
    level: int = Field(ge=1, le=4)
    situation: str = Field(max_length=16)
    focus: str | None = Field(None, max_length=64)
    ladder: str | None = None
    misconception: str | None = None
    competency: str | None = None
    line: int | None = None
    text: str = Field(max_length=4000)
    steps: list[str] | None = None


class OfflineCapsuleResult(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    capsule: uuid.UUID
    payload: dict[str, Any]


class SyncIn(BaseModel):
    events: list[OfflineEvent] = Field(default_factory=list, max_length=offline.MAX_BATCH)
    hints: list[OfflineHint] = Field(default_factory=list, max_length=offline.MAX_BATCH)
    capsule_results: list[OfflineCapsuleResult] = Field(default_factory=list, max_length=offline.MAX_BATCH)


@router.post("/sync")
def sync(body: SyncIn, db: Session = Depends(get_db), user: m.User = Depends(require_roles("student"))):
    """Reçoit la file d'envoi du téléphone. Rejouable : ce qui est déjà reçu est marqué « duplicate »."""
    student, crs = _resolve(db, user, "me", None)
    pack = load_pack_cached(db, course_pack_row(db, crs))
    try:
        return offline.sync(db, user, student, crs, pack, body.model_dump(exclude_none=False))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
