"""Dossier « Cours » de l'élève (espace Vie de classe)."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app import models as m
from app.auth.deps import require_roles
from app.db import get_db
from app.services import course_library as lib
from app.services import extraction as ex

router = APIRouter(prefix="/api/me/library", tags=["dossier cours"])
student = require_roles("student")


def _fail(exc: lib.LibraryError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


@router.get("")
def my_library(db: Session = Depends(get_db), user: m.User = Depends(student)):
    return lib.library(db, user)


@router.get("/files/{resource_id}")
def course_file(resource_id: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        res = lib.file_for(db, user, resource_id)
        data = ex.resource_bytes(res)
    except lib.LibraryError as exc:
        raise _fail(exc) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, "Fichier indisponible") from exc
    disposition = f"inline; filename*=UTF-8''{quote(res.original_filename or res.title)}"
    return Response(data, media_type=res.mime_type, headers={"Content-Disposition": disposition})


@router.get("/{course_code}")
def my_subject(course_code: str, db: Session = Depends(get_db), user: m.User = Depends(student)):
    try:
        return lib.subject(db, user, course_code)
    except lib.LibraryError as exc:
        raise _fail(exc) from exc
