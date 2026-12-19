"""Rôles attribués sur un périmètre et droits nommés (document de référence v1.3, 20.10).

Le code vérifie un DROIT (`has_permission(db, user, "users.import", institution_id=...)`), jamais un nom de rôle.
Un rôle posé sur une organisation couvre tous les établissements de ses sous-organisations.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "platform_admin": frozenset({"platform.manage", "organization.manage", "institution.manage", "settings.manage",
                                 "users.manage", "users.import", "classes.manage", "content.validate",
                                 "students.view", "analytics.view", "guardians.manage",
                                 "attendance.manage"}),
    "org_admin": frozenset({"organization.manage", "institution.manage", "settings.manage", "users.manage",
                            "users.import", "classes.manage", "analytics.view", "guardians.manage",
                            "attendance.manage"}),
    "school_admin": frozenset({"institution.manage", "settings.manage", "users.manage", "users.import",
                               "classes.manage", "students.view", "analytics.view", "guardians.manage",
                               "attendance.manage"}),
    "content_lead": frozenset({"content.validate"}),
    "teacher": frozenset({"chapter.publish", "content.propose", "students.view", "students.reset_code"}),
    "student": frozenset({"learning.do"}),
    "inspector": frozenset({"analytics.view"}),
    "guardian": frozenset({"child.view", "consent.give", "notifications.read"}),
}
ROLES = tuple(ROLE_PERMISSIONS)
LEGACY_ROLE = {"teacher": "teacher", "student": "student", "parent": "guardian"}
"""Rôle principal historique (`app_user.role`) → rôle sur l'établissement ; « admin » : voir `default_role`."""


def default_role(user: m.User) -> tuple[str, str, str]:
    """Rôle sur périmètre équivalent au rôle principal d'un compte (reprise des comptes existants, création)."""
    if user.role == "admin":
        if user.institution_id is None:
            return "platform_admin", "platform", ""
        return "school_admin", "institution", str(user.institution_id)
    return LEGACY_ROLE[user.role], "institution", str(user.institution_id) if user.institution_id else ""


def grant(db: Session, user: m.User, role: str, scope_type: str, scope_key: str = "",
          granted_by: uuid.UUID | None = None) -> m.RoleAssignment:
    if role not in ROLE_PERMISSIONS:
        raise ValueError(f"Rôle inconnu : {role}")
    ra = db.scalar(select(m.RoleAssignment).where(m.RoleAssignment.user_id == user.id, m.RoleAssignment.role == role,
                                                  m.RoleAssignment.scope_type == scope_type,
                                                  m.RoleAssignment.scope_key == scope_key))
    if ra is None:
        ra = m.RoleAssignment(user_id=user.id, role=role, scope_type=scope_type, scope_key=scope_key,
                              granted_by=granted_by)
        db.add(ra)
        db.flush()
    return ra


def grant_default(db: Session, user: m.User) -> m.RoleAssignment:
    return grant(db, user, *default_role(user))


@dataclass(frozen=True)
class Scope:
    """Établissements visibles par un compte ; `all_institutions` pour la plateforme."""

    all_institutions: bool
    institution_ids: frozenset[uuid.UUID]

    def allows(self, institution_id: uuid.UUID | None) -> bool:
        return self.all_institutions or (institution_id is not None and institution_id in self.institution_ids)

    def as_setting(self) -> str:
        """Valeur de `neorys.scope` lue par les politiques RLS."""
        return "*" if self.all_institutions else ",".join(sorted(str(i) for i in self.institution_ids))


def _org_subtree(db: Session, root: uuid.UUID) -> set[uuid.UUID]:
    ids, frontier = {root}, {root}
    while frontier:
        frontier = set(db.scalars(select(m.Organization.id).where(m.Organization.parent_id.in_(frontier)))) - ids
        ids |= frontier
    return ids


def _institutions_of(db: Session, ra: m.RoleAssignment) -> set[uuid.UUID] | None:
    """Établissements couverts par une attribution ; None : tous."""
    t, k = ra.scope_type, ra.scope_key
    if t == "platform":
        return None
    if t == "country":
        return set(db.scalars(select(m.Institution.id).where(m.Institution.country == k)))
    if t == "organization":
        return set(db.scalars(select(m.Institution.id).where(
            m.Institution.organization_id.in_(_org_subtree(db, uuid.UUID(k))))))
    if t == "institution":
        return {uuid.UUID(k)}
    model = m.Group if t == "group" else m.Course
    inst = db.scalar(select(model.institution_id).where(model.id == uuid.UUID(k)))
    return {inst} if inst else set()


def assignments(db: Session, user: m.User) -> list[m.RoleAssignment]:
    return list(db.scalars(select(m.RoleAssignment).where(m.RoleAssignment.user_id == user.id)))


def scope_of(db: Session, user: m.User) -> Scope:
    ids: set[uuid.UUID] = set()
    for ra in assignments(db, user):
        covered = _institutions_of(db, ra)
        if covered is None:
            return Scope(True, frozenset())
        ids |= covered
    if not ids and user.institution_id is not None:  # compte sans attribution : son établissement seulement
        ids.add(user.institution_id)
    return Scope(False, frozenset(ids))


def has_permission(db: Session, user: m.User, permission: str, *, institution_id: uuid.UUID | None = None) -> bool:
    """Vrai si une attribution du compte donne ce droit sur l'établissement visé (ou n'importe où si non précisé).

    Une attribution sur une classe ou un cours ne donne pas de droit sur tout l'établissement."""
    for ra in assignments(db, user):
        if permission not in ROLE_PERMISSIONS.get(ra.role, ()):
            continue
        if institution_id is None:
            return True
        if ra.scope_type in ("group", "course"):
            continue
        covered = _institutions_of(db, ra)
        if covered is None or institution_id in covered:
            return True
    return False
