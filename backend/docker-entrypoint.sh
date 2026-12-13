#!/bin/sh
# Démarrage du backend : migrations, puis base de démonstration si elle est vide, puis la commande.
set -e
echo "Migrations Alembic..."
alembic upgrade head
if [ "${NEORYS_SEED_DEMO:-true}" = "true" ]; then
  python -m app.cli seed-demo --if-empty
fi
exec "$@"
