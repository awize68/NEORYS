#!/usr/bin/env bash
# Keycloak de développement, sans Docker : royaume « neorys » (client de NEORYS) et royaume « ent-demo » (ENT simulé,
# comptes fictifs), reliés comme le seront un vrai ENT ou le GAR (docs/11-connexion-ent-et-traces-xapi.md).
#
#   ./scripts/keycloak-dev.sh            télécharge Keycloak la première fois, configure NEORYS et le lance (port 8080)
#   ./scripts/keycloak-dev.sh --reset    efface la base de Keycloak et réimporte les deux royaumes
#   ./scripts/keycloak-dev.sh --no-start prépare tout (Java, Keycloak, royaumes, backend/.env) sans lancer Keycloak
#   KC_HOST=192.168.1.20 ./scripts/keycloak-dev.sh   adresse vue par le navigateur (défaut : première IP de la VM)
#
# À lancer dans un deuxième terminal, à côté de ./scripts/dev.sh. Ctrl+C arrête Keycloak.
# Pour qu'il tourne en permanence (démarrage de la VM, arrière-plan) : ./scripts/keycloak-service.sh install (docs/31).
# Console d'administration : http://<IP>:8080/admin (admin / admin, développement uniquement).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KC_VERSION="${KC_VERSION:-26.8.2}"
KC_PORT="${KC_PORT:-8080}"
VAR="$ROOT/backend/var/keycloak"
KC_HOME="$VAR/keycloak-$KC_VERSION"
RESET=false
START=true
for arg in "$@"; do
  case "$arg" in
    --reset) RESET=true ;;
    --no-start) START=false ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "Option inconnue : $arg" >&2; exit 2 ;;
  esac
done
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi

# --------------------------------------------------------------------------- Java et Keycloak
if ! java -version 2>&1 | grep -qE 'version "(2[1-9]|[3-9][0-9])'; then
  step "Java 21 (requis par Keycloak)"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq openjdk-21-jre-headless >/dev/null 2>&1 \
    || $SUDO apt-get install -y -qq default-jre-headless >/dev/null
fi
mkdir -p "$VAR"
if [ ! -x "$KC_HOME/bin/kc.sh" ]; then
  step "Téléchargement de Keycloak $KC_VERSION (environ 170 Mo, une seule fois)"
  curl -fL --progress-bar -o "$VAR/keycloak.tar.gz" \
    "https://github.com/keycloak/keycloak/releases/download/$KC_VERSION/keycloak-$KC_VERSION.tar.gz"
  tar xzf "$VAR/keycloak.tar.gz" -C "$VAR"
  rm -f "$VAR/keycloak.tar.gz"
fi

# --------------------------------------------------------------------------- adresse et secrets
HOST="${KC_HOST:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
HOST="${HOST:-localhost}"
KC_URL="http://$HOST:$KC_PORT"
APP_URL="http://$HOST:5173"
SECRETS="$VAR/secrets.env"
if [ ! -f "$SECRETS" ]; then
  umask 077
  printf 'CLIENT_SECRET=%s\nBROKER_SECRET=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > "$SECRETS"
fi
# shellcheck disable=SC1090
. "$SECRETS"

REALMS_SUM="$(cat "$ROOT/keycloak/realm-neorys.json" "$ROOT/keycloak/realm-ent-demo.json" | sha256sum | cut -c1-16)"
if $RESET || [ ! -f "$VAR/host" ] || [ "$(cat "$VAR/host")" != "$HOST" ] \
   || [ "$(cat "$VAR/realms.sum" 2>/dev/null)" != "$REALMS_SUM" ]; then
  # Première fois, VM qui a changé d'adresse, ou royaumes modifiés dans le dépôt : on réimporte.
  step "Royaumes neorys et ent-demo pour $KC_URL"
  rm -rf "$KC_HOME/data/h2" "$KC_HOME/data/import"
  mkdir -p "$KC_HOME/data/import"
  for f in realm-neorys.json realm-ent-demo.json; do
    sed -e "s#__KC_URL__#$KC_URL#g" -e "s#__APP_URL__#$APP_URL#g" \
        -e "s#__CLIENT_SECRET__#$CLIENT_SECRET#g" -e "s#__BROKER_SECRET__#$BROKER_SECRET#g" \
        "$ROOT/keycloak/$f" > "$KC_HOME/data/import/$f"
  done
  echo "$HOST" > "$VAR/host"
  echo "$REALMS_SUM" > "$VAR/realms.sum"
fi

# --------------------------------------------------------------------------- NEORYS : backend/.env et démo
step "Configuration de NEORYS (backend/.env)"
ENV="$ROOT/backend/.env"
[ -f "$ENV" ] || cp "$ROOT/backend/.env.example" "$ENV"
set_env() {  # remplace ou ajoute NOM=valeur
  if grep -qE "^$1=" "$ENV"; then sed -i "s#^$1=.*#$1=$2#" "$ENV"; else echo "$1=$2" >> "$ENV"; fi
}
grep -q '^# Connexion par l.ENT' "$ENV" || printf '\n# Connexion par l%sENT (écrit par scripts/keycloak-dev.sh)\n' "'" >> "$ENV"
set_env OIDC_ENABLED true
set_env OIDC_ISSUER "$KC_URL/realms/neorys"
set_env OIDC_CLIENT_ID neorys
set_env OIDC_CLIENT_SECRET "$CLIENT_SECRET"
set_env OIDC_IDP_HINT ent-demo
echo "OIDC_ISSUER=$KC_URL/realms/neorys (redémarrer ./scripts/dev.sh pour la prendre en compte)"
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  # Sans effet bloquant : au démarrage de la VM, PostgreSQL peut ne pas être encore prêt, Keycloak démarre quand même.
  (cd "$ROOT/backend" && .venv/bin/alembic upgrade head >/dev/null 2>&1 && .venv/bin/python -m app.cli ent-demo-links) \
    || echo "Liens ENT de démonstration non écrits (base NEORYS indisponible ?) : relancer ./scripts/keycloak-dev.sh --no-start"
fi
$START || { echo "Keycloak est prêt, non lancé (--no-start)."; exit 0; }

# --------------------------------------------------------------------------- lancement
step "Keycloak $KC_VERSION sur $KC_URL"
cat <<MSG
Connexion par l'ENT simulé : http://$HOST:5173 > « Se connecter avec l'ENT », mot de passe demo pour tous.
  martin (Mme Martin, 3e A)   tom, ines, sami (leurs traces de démo)   lina (nouvelle élève de 3e A)
  bernard (M. Bernard, 3e B : son cours est créé à sa première connexion)   noe (élève de 3e B)
  parent (Alex Fictif, parent d'Inès : consentement puis « Mes enfants »)   direction (profil non ouvert : refusé)
MSG
export KC_BOOTSTRAP_ADMIN_USERNAME="${KC_BOOTSTRAP_ADMIN_USERNAME:-admin}"
export KC_BOOTSTRAP_ADMIN_PASSWORD="${KC_BOOTSTRAP_ADMIN_PASSWORD:-admin}"
export JAVA_OPTS_KC_HEAP="${JAVA_OPTS_KC_HEAP:--Xms64m -Xmx512m}"
exec "$KC_HOME/bin/kc.sh" start-dev --http-port "$KC_PORT" --hostname "$KC_URL" --import-realm
