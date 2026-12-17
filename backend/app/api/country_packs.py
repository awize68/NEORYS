"""Packs pays (lot S4) : consultation des packs et des programmes, correspondance avec les chapitres."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import current_user
from app.country_packs import service
from app.country_packs.loader import GENERIC, CountryPackError, available, get_pack
from app.db import get_db

router = APIRouter(prefix="/api/country-packs", tags=["packs pays"])


@router.get("")
def list_packs(db: Session = Depends(get_db), user: m.User = Depends(current_user)):
    used = {c.code: c.pack_code or GENERIC for c in db.scalars(select(m.Country))}
    packs = []
    for code in available():
        p = get_pack(code)
        packs.append({"code": code, "ref": p.ref, "name": p.manifest.name, "country": p.manifest.country,
                      "levels": len(p.structure.levels), "used_by": sorted(k for k, v in used.items() if v == code)})
    return {"packs": packs}


@router.get("/chapters/{chapter}")
def chapter_programmes(chapter: str, user: m.User = Depends(current_user)):
    """Programmes auxquels un chapitre est rattaché (le même chapitre peut servir dans plusieurs pays)."""
    return {"chapter": chapter, "programmes": service.programmes_of_chapter(chapter)}


@router.get("/{code}")
def pack_detail(code: str, user: m.User = Depends(current_user)):
    try:
        return service.summary(get_pack(code))
    except CountryPackError as exc:
        raise HTTPException(404, str(exc)) from exc
