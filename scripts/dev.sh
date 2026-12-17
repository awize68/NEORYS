#!/usr/bin/env bash
# Lance NEORYS sans Docker : API (port 8000) et interface (port 5173), accessibles depuis l'hôte.
# Ctrl+C arrête les deux. Prérequis : ./scripts/setup-ubuntu.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -x "$ROOT/backend/.venv/bin/uvicorn" ] || { echo "Lancez d'abord ./scripts/setup-ubuntu.sh" >&2; exit 1; }

# PostgreSQL arrêté (VM redémarrée sans systemd, conteneur...) : on le relance.
if ! pg_isready -q -h localhost 2>/dev/null; then
  PG_MAJOR="$(ls /usr/lib/postgresql | sort -V | tail -1)"
  if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
  $SUDO systemctl start postgresql 2>/dev/null || $SUDO pg_ctlcluster "$PG_MAJOR" main start
fi

cd "$ROOT/backend"
.venv/bin/alembic upgrade head   # compte propriétaire (NEORYS_MIGRATION_DATABASE_URL), sinon NEORYS_DATABASE_URL
.venv/bin/python -m app.cli ensure-app-role   # compte applicatif dédié (RLS) ; sans effet s'il n'y en a pas
.venv/bin/python -m app.cli seed-demo --if-empty
.venv/bin/python -m app.cli xapi-backfill --quiet   # traces xAPI des traces enregistrées avant leur mise en place

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM

.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
pids+=($!)
(cd "$ROOT/frontend" && npm install --no-audit --no-fund --silent && NEORYS_API_URL=http://localhost:8000 npm run dev -- --host 0.0.0.0) &
pids+=($!)

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "NEORYS : http://localhost:5173  (depuis Windows : http://${IP:-<IP de la VM>}:5173)"
echo "API    : http://localhost:8000/docs"
wait -n "${pids[@]}"
