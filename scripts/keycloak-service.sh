#!/usr/bin/env bash
# Keycloak permanent sur la VM : un service systemd « neorys-keycloak » qui démarre avec la VM, tourne en arrière-plan
# (sans terminal) et redémarre s'il s'arrête. Les comptes et réglages de Keycloak restent d'un redémarrage à l'autre.
#
#   ./scripts/keycloak-service.sh install     prépare Keycloak, crée le service, l'active au démarrage et le lance
#   ./scripts/keycloak-service.sh status      état du service et adresse de Keycloak
#   ./scripts/keycloak-service.sh logs        journal en direct (Ctrl+C pour quitter, le service continue)
#   ./scripts/keycloak-service.sh restart     relance (après un git pull qui modifie les royaumes, par exemple)
#   ./scripts/keycloak-service.sh reset       efface la base de Keycloak, réimporte les royaumes et relance
#   ./scripts/keycloak-service.sh uninstall   arrête et supprime le service (Keycloak reste téléchargé)
#   KC_HOST=192.168.1.30 ./scripts/keycloak-service.sh install   adresse vue par le navigateur (défaut : IP de la VM)
#
# Le service exécute ./scripts/keycloak-dev.sh, avec le compte qui a lancé « install ». Détails : docs/31.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE=neorys-keycloak
UNIT="/etc/systemd/system/$SERVICE.service"
KC_PORT="${KC_PORT:-8080}"
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { echo "$*" >&2; exit 1; }

[ -d /run/systemd/system ] || die "systemd n'est pas actif sur cette machine : lancer ./scripts/keycloak-dev.sh dans un terminal."

# Compte qui fera tourner Keycloak : celui à qui appartiennent déjà ses fichiers (backend/var/keycloak), sinon le
# propriétaire du dépôt. Root convient aussi : c'est le cas d'une VM où tout a été lancé en root.
if [ -d "$ROOT/backend/var/keycloak" ]; then RUN_USER="$(stat -c '%U' "$ROOT/backend/var/keycloak")"
else RUN_USER="$(stat -c '%U' "$ROOT")"; fi
as_user() {
  if [ "$(id -un)" = "$RUN_USER" ]; then "$@"
  elif [ "$(id -u)" -eq 0 ]; then runuser -u "$RUN_USER" -- "$@"
  else sudo -u "$RUN_USER" "$@"; fi
}

kc_host() {  # adresse enregistrée par keycloak-dev.sh, sinon celle qu'on donne, sinon la première IP de la VM
  local h="${KC_HOST:-}"
  [ -n "$h" ] || h="$(hostname -I 2>/dev/null | awk '{print $1}')"
  echo "${h:-localhost}"
}

wait_ready() {  # Keycloak met 20 à 60 s à démarrer
  local url="$1" i
  printf 'Démarrage de Keycloak'
  for i in $(seq 1 90); do
    if curl -fs -o /dev/null "$url/realms/neorys/.well-known/openid-configuration"; then
      printf ' : prêt.\n'; return 0
    fi
    if ! systemctl is-active -q "$SERVICE"; then printf '\n'; break; fi
    printf '.'; sleep 2
  done
  echo "Keycloak ne répond pas encore. Journal : ./scripts/keycloak-service.sh logs" >&2
  return 1
}

install() {
  local host; host="$(kc_host)"
  step "Préparation de Keycloak pour http://$host:$KC_PORT"
  # Java, téléchargement, royaumes, backend/.env : comme au premier plan, sans lancer.
  if systemctl is-active -q "$SERVICE" 2>/dev/null; then $SUDO systemctl stop "$SERVICE"; fi
  if curl -s -o /dev/null "http://127.0.0.1:$KC_PORT/"; then
    die "Le port $KC_PORT est déjà pris : arrêter d'abord le Keycloak lancé dans un terminal (Ctrl+C), puis recommencer."
  fi
  as_user env KC_HOST="$host" KC_PORT="$KC_PORT" "$ROOT/scripts/keycloak-dev.sh" --no-start

  step "Service systemd $SERVICE (compte $RUN_USER)"
  # L'adresse est figée dans le service : au démarrage, le réseau peut ne pas encore avoir d'IP, et une autre adresse
  # ferait réimporter les royaumes.
  $SUDO tee "$UNIT" >/dev/null <<UNIT
[Unit]
Description=Keycloak de NEORYS (connexion par l'ENT simulé)
Documentation=file://$ROOT/docs/31-keycloak-permanent.md
Wants=network-online.target
After=network-online.target postgresql.service

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$ROOT
Environment=KC_HOST=$host
Environment=KC_PORT=$KC_PORT
ExecStart=$ROOT/scripts/keycloak-dev.sh
Restart=on-failure
RestartSec=10
TimeoutStopSec=60
SuccessExitStatus=143

[Install]
WantedBy=multi-user.target
UNIT
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable -q "$SERVICE"
  $SUDO systemctl restart "$SERVICE"
  wait_ready "http://$host:$KC_PORT" || true
  cat <<MSG

Keycloak tourne en arrière-plan et redémarrera avec la VM.
  Console : http://$host:$KC_PORT/admin (admin / admin, développement uniquement)
  État : ./scripts/keycloak-service.sh status    Journal : ./scripts/keycloak-service.sh logs
Relancer ./scripts/dev.sh s'il tournait déjà, pour qu'il lise backend/.env.
MSG
}

need_unit() { [ -f "$UNIT" ] || die "Service absent : ./scripts/keycloak-service.sh install"; }
unit_host() { sed -n 's/^Environment=KC_HOST=//p' "$UNIT"; }

case "${1:-}" in
  install) install ;;
  status)
    need_unit
    systemctl --no-pager status "$SERVICE" | head -n 5 || true
    echo "Adresse : http://$(unit_host):$KC_PORT   démarrage automatique : $(systemctl is-enabled "$SERVICE")"
    ;;
  logs) need_unit; exec journalctl -u "$SERVICE" -f -n 50 ;;
  restart)
    need_unit
    $SUDO systemctl restart "$SERVICE"
    wait_ready "http://$(unit_host):$KC_PORT"
    ;;
  reset)
    need_unit
    $SUDO systemctl stop "$SERVICE"
    as_user env KC_HOST="$(unit_host)" KC_PORT="$KC_PORT" "$ROOT/scripts/keycloak-dev.sh" --reset --no-start
    $SUDO systemctl start "$SERVICE"
    wait_ready "http://$(unit_host):$KC_PORT"
    ;;
  uninstall)
    $SUDO systemctl disable --now -q "$SERVICE" 2>/dev/null || true
    $SUDO rm -f "$UNIT"
    $SUDO systemctl daemon-reload
    echo "Service supprimé. ./scripts/keycloak-dev.sh reste utilisable au premier plan."
    ;;
  *) sed -n '2,13p' "$0"; [ -z "${1:-}" ] || [ "$1" = "-h" ] || [ "$1" = "--help" ] || exit 2 ;;
esac
