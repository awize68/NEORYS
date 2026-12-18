"""Cloisonnement par établissement dans PostgreSQL (sécurité au niveau des lignes, RLS).

Chaque transaction pose `neorys.scope` : « * » pour un traitement système (amorçage, CLI, connexion avant
authentification), sinon la liste des établissements du compte courant (`set_scope`). Les politiques créées par la
migration 0011 n'ouvrent que les lignes de ces établissements ; sans `neorys.scope`, aucune ligne.

PostgreSQL n'applique pas la RLS au propriétaire des tables ni à un superutilisateur : en production, l'application
se connecte avec un rôle dédié sans ces privilèges (docs/12-socle-multi-pays.md). Le contrôle d'accès applicatif
(app/auth/deps.py) reste en place ; la RLS est une seconde barrière.
"""
from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.orm import Session

SCOPE_KEY = "neorys_scope"
SYSTEM = "*"

RLS_TABLES: dict[str, str] = {
    "institution": "id",
    "school_year": "institution_id",
    "student_group": "institution_id",
    "course": "institution_id",
    "app_user": "institution_id",
    "guardianship": "institution_id",
    "notification": "institution_id",
    "attendance_call": "institution_id",
    "attendance_record": "institution_id",
}
"""Tables cloisonnées et colonne qui porte l'établissement. Les tables de traces suivront (lot S5)."""


def set_scope(db: Session, scope: str) -> None:
    """Restreint la session aux établissements de `scope` (valeur de `Scope.as_setting`), dès maintenant."""
    db.info[SCOPE_KEY] = scope
    db.connection().exec_driver_sql("SELECT set_config('neorys.scope', %s, true)", (scope,))


@event.listens_for(Session, "after_begin")
def _apply_scope(session: Session, transaction, connection) -> None:  # noqa: ANN001
    if connection.dialect.name != "postgresql":
        return
    connection.exec_driver_sql("SELECT set_config('neorys.scope', %s, true)",
                               (session.info.get(SCOPE_KEY, SYSTEM),))
