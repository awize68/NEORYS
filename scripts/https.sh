#!/usr/bin/env bash
# NEORYS en HTTPS sur la VM, devant ./scripts/dev.sh, avec Caddy (certificat Let's Encrypt automatique).
#
#   ./scripts/https.sh neorys.mon-lycee.fr   nom de domaine qui pointe vers la VM, ports 80 et 443 ouverts :
#                                            vrai certificat, renouvelé tout seul (à utiliser avec Moodle)
#   ./scripts/https.sh 192.168.1.20          sans nom de domaine : certificat interne (le navigateur affiche
#                                            un avertissement) ; pour essayer, pas pour Moodle
#
# Caddy reçoit https://… et transmet au serveur de NEORYS (port 5173), qui transmet lui-même /api au port 8000.
# Rien d'autre ne change : on continue à lancer ./scripts/dev.sh.
set -euo pipefail
SITE="${1:-}"
[ -n "$SITE" ] || { echo "Usage : $0 <nom-de-domaine | adresse IP>" >&2; exit 1; }

if ! command -v caddy >/dev/null; then
  echo "Installation de Caddy (dépôt officiel)…"
  sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update && sudo apt-get install -y caddy
fi

TLS=""
if [[ "$SITE" =~ ^[0-9.]+$ ]]; then
  TLS="tls internal"
  echo "Adresse IP : certificat interne (avertissement du navigateur). Avec un nom de domaine, le certificat est valide."
fi

sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
# Généré par scripts/https.sh (NEORYS)
$SITE {
  $TLS
  encode gzip
  # Le serveur de développement n'accepte que les noms qu'il connaît : on lui présente localhost.
  reverse_proxy 127.0.0.1:5173 {
    header_up Host localhost:5173
  }
}
EOF
sudo systemctl enable --now caddy
sudo systemctl reload caddy
echo
echo "NEORYS : https://$SITE  (gardez ./scripts/dev.sh lancé)"
echo "Écran Moodle du Responsable : mettez « Adresse de NEORYS » = https://$SITE"
echo "Moodle simulé : cd backend && .venv/bin/python -m app.cli demo-moodle --tool-url https://$SITE"
