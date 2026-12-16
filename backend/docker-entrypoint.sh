#!/bin/sh
# Démarrage du backend : migrations, puis base de démonstration si elle est vide, puis la commande.
set -e
echo "Migrations Alembic (compte propriétaire)..."
alembic upgrade head
# Compte applicatif dédié (RLS) : créé ou mis à jour si NEORYS_DATABASE_URL désigne un autre compte que le propriétaire.
if [ -n "${NEORYS_MIGRATION_DATABASE_URL:-}" ]; then
  python -m app.cli ensure-app-role
fi
if [ "${NEORYS_SEED_DEMO:-true}" = "true" ]; then
  python -m app.cli seed-demo --if-empty
fi
exec "$@"
