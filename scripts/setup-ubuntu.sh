#!/usr/bin/env bash
# Installation de NEORYS sans Docker, sur Ubuntu 24.04 ou 26.04 (VM ou machine).
# Idempotent : on peut le relancer sans risque ; il ne refait que ce qui manque.
#
#   ./scripts/setup-ubuntu.sh             installe tout (PostgreSQL + pgvector, Python, Node, base de démo)
#   ./scripts/setup-ubuntu.sh --ollama    installe aussi Ollama dans la VM et télécharge le modèle
#
# Ensuite : ./scripts/dev.sh  (lance l'API et l'interface)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WITH_OLLAMA=false
for arg in "$@"; do
  case "$arg" in
    --ollama) WITH_OLLAMA=true ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Option inconnue : $arg" >&2; exit 2 ;;
  esac
done

if [ "$(id -u)" -eq 0 ]; then SUDO=""; AS_PG="runuser -u postgres --"; else SUDO="sudo"; AS_PG="sudo -u postgres"; fi
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
DB_USER=neorys DB_PASS=neorys

# --------------------------------------------------------------------------- paquets système
step "Paquets système (PostgreSQL, Python, Node)"
export DEBIAN_FRONTEND=noninteractive
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq postgresql python3 python3-venv python3-pip nodejs npm curl ca-certificates git >/dev/null
PG_MAJOR="$(ls /usr/lib/postgresql | sort -V | tail -1)"
$SUDO apt-get install -y -qq "postgresql-${PG_MAJOR}-pgvector" >/dev/null
echo "PostgreSQL ${PG_MAJOR}, $(python3 --version), Node $(node --version)"

NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
if [ "$NODE_MAJOR" -lt 20 ]; then
  echo "Node $NODE_MAJOR est trop ancien pour Vite (20.19 ou plus requis). Installez Node 22 (https://nodejs.org)." >&2
  exit 1
fi

# --------------------------------------------------------------------------- base de données
step "PostgreSQL : démarrage, rôle et bases"
if [ -d /run/systemd/system ]; then
  $SUDO systemctl enable --now postgresql >/dev/null
else  # conteneur ou WSL sans systemd
  $SUDO pg_ctlcluster "$PG_MAJOR" main start 2>/dev/null || true
fi
for _ in $(seq 1 30); do
  $AS_PG psql -qtAc 'select 1' >/dev/null 2>&1 && break
  sleep 1
done

psql_admin() { (cd /tmp && $AS_PG psql -v ON_ERROR_STOP=1 -qtA "$@"); }
# Le rôle est superutilisateur comme dans Docker : les tests recréent le schéma et l'extension vector.
if [ "$(psql_admin -c "select 1 from pg_roles where rolname='${DB_USER}'")" != "1" ]; then
  psql_admin -c "create role ${DB_USER} login superuser password '${DB_PASS}'"
fi
for db in neorys neorys_test; do
  if [ "$(psql_admin -c "select 1 from pg_database where datname='${db}'")" != "1" ]; then
    psql_admin -c "create database ${db} owner ${DB_USER}"
  fi
  psql_admin -d "$db" -c "create extension if not exists vector"
done
echo "Bases neorys et neorys_test prêtes (utilisateur ${DB_USER})."

# --------------------------------------------------------------------------- backend Python
step "Backend : environnement Python et dépendances"
cd "$ROOT/backend"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-dev.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo "backend/.env créé à partir de backend/.env.example (à adapter : modèle de langage)."
else
  echo "backend/.env existe déjà : conservé."
fi

step "Backend : migrations et données de démonstration"
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli seed-demo --if-empty

# --------------------------------------------------------------------------- frontend
step "Frontend : dépendances npm"
cd "$ROOT/frontend"
npm ci --no-audit --no-fund --loglevel=error

# --------------------------------------------------------------------------- Ollama (option)
if $WITH_OLLAMA; then
  step "Ollama dans la VM"
  if ! command -v ollama >/dev/null 2>&1; then
    curl -fsSL https://ollama.com/install.sh | sh
  fi
  MODEL="$(grep -E '^OLLAMA_MODEL=' "$ROOT/backend/.env" | cut -d= -f2 || true)"
  ollama pull "${MODEL:-qwen3.5:9b}"
fi

step "Terminé"
cat <<MSG
Lancer NEORYS :   ./scripts/dev.sh
Puis ouvrir :     http://localhost:5173  (depuis Windows : http://<IP de la VM>:5173, voir \`hostname -I\`)
Tests backend :   cd backend && .venv/bin/python -m pytest
Modèle de langage : voir backend/.env (LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL).
MSG
