"""Identifiants externes (UAI, code de classe de l'ENT, code national, identifiant d'un SIS...).

Systèmes connus aujourd'hui :
  - `uai`     : institution, code UAI français transmis par l'ENT ;
  - `ent:div` : group, code de classe de l'ENT (unique dans un établissement : scope = établissement).
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m

UAI = "uai"
ENT_CLASS = "ent:div"


def find(db: Session, system: str, object_type: str, value: str, scope_id: uuid.UUID | None = None) -> uuid.UUID | None:
    """Identifiant NEORYS de l'objet portant `value` dans `system`, ou None."""
    q = select(m.ExternalRef.object_id).where(m.ExternalRef.system == system, m.ExternalRef.object_type == object_type,
                                              m.ExternalRef.value == value)
    q = q.where(m.ExternalRef.scope_id.is_(None) if scope_id is None else m.ExternalRef.scope_id == scope_id)
    return db.scalar(q)


def value_of(db: Session, system: str, object_type: str, object_id: uuid.UUID) -> str | None:
    return db.scalar(select(m.ExternalRef.value).where(m.ExternalRef.system == system,
                                                       m.ExternalRef.object_type == object_type,
                                                       m.ExternalRef.object_id == object_id))


def set_ref(db: Session, system: str, object_type: str, object_id: uuid.UUID, value: str,
            scope_id: uuid.UUID | None = None) -> m.ExternalRef:
    """Pose (ou remplace) l'identifiant de l'objet dans `system`."""
    ref = db.scalar(select(m.ExternalRef).where(m.ExternalRef.system == system,
                                                m.ExternalRef.object_type == object_type,
                                                m.ExternalRef.object_id == object_id))
    if ref is None:
        ref = m.ExternalRef(system=system, object_type=object_type, object_id=object_id)
        db.add(ref)
    ref.value, ref.scope_id = value, scope_id
    db.flush()
    return ref


def objects_with(db: Session, system: str, object_type: str, scope_id: uuid.UUID | None = None) -> set[uuid.UUID]:
    """Objets qui ont un identifiant dans `system` (ex. classes gérées par l'ENT d'un établissement)."""
    q = select(m.ExternalRef.object_id).where(m.ExternalRef.system == system, m.ExternalRef.object_type == object_type)
    if scope_id is not None:
        q = q.where(m.ExternalRef.scope_id == scope_id)
    return set(db.scalars(q))
