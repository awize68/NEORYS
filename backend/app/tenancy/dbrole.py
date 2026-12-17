"""Compte de base de données dédié à l'application, pour que la RLS s'applique (docs/12-socle-multi-pays.md).

PostgreSQL n'applique pas la RLS au propriétaire des tables ni à un superutilisateur. On sépare donc :
  - le compte PROPRIÉTAIRE (NEORYS_MIGRATION_DATABASE_URL) : migrations Alembic, création du compte applicatif ;
  - le compte APPLICATIF (NEORYS_DATABASE_URL) : NOSUPERUSER, NOBYPASSRLS, droits de lecture et d'écriture seulement.

`ensure_app_role` est idempotent : il crée ou met à jour le compte applicatif (mot de passe compris), lui donne les
droits sur les tables existantes et, par défaut, sur celles que les migrations créeront ensuite.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@dataclass
class RoleStatus:
    user: str
    superuser: bool
    bypass_rls: bool
    owns_tables: bool

    @property
    def rls_active(self) -> bool:
        return not (self.superuser or self.bypass_rls or self.owns_tables)


def ensure_app_role(owner_url: str, app_url: str) -> str:
    owner, app = make_url(owner_url), make_url(app_url)
    if not app.username or app.username == owner.username:
        return (f"Le compte applicatif est le propriétaire ({owner.username}) : rien à créer, la RLS reste inactive. "
                "Donner à NEORYS_DATABASE_URL un autre compte (ex. neorys_app).")
    if not app.password:
        raise ValueError("NEORYS_DATABASE_URL doit contenir le mot de passe du compte applicatif.")
    eng = create_engine(owner_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as c:
            q = c.dialect.identifier_preparer.quote
            role, own = q(app.username), q(owner.username)
            pwd = c.scalar(text("SELECT quote_literal(:p)"), {"p": app.password})
            exists = c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": app.username})
            verb = "ALTER" if exists else "CREATE"
            c.execute(text(f"{verb} ROLE {role} LOGIN PASSWORD {pwd} "
                           "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"))
            db = q(c.scalar(text("SELECT current_database()")))
            for stmt in (
                f"GRANT CONNECT ON DATABASE {db} TO {role}",
                f"GRANT USAGE ON SCHEMA public TO {role}",
                f"GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO {role}",
                f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}",
                f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {role}",
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {own} IN SCHEMA public "
                f"GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO {role}",
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {own} IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role}",
            ):
                c.execute(text(stmt))
    finally:
        eng.dispose()
    return f"Compte applicatif {app.username} {'mis à jour' if exists else 'créé'} ; droits accordés."


def role_status(url: str) -> RoleStatus:
    eng = create_engine(url)
    try:
        with eng.connect() as c:
            row = c.execute(text("""SELECT current_user, r.rolsuper, r.rolbypassrls,
                                           EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'student_group'
                                                   AND tableowner = current_user)
                                    FROM pg_roles r WHERE r.rolname = current_user""")).one()
    finally:
        eng.dispose()
    return RoleStatus(*row)
