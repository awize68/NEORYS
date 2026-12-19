# 31. Keycloak permanent sur la VM

*Décembre 2026. VM Ubuntu, dépôt dans `/opt/NEORYS`, sans Docker. Moodle n'est pas concerné.*

## Ce qui change

Jusqu'ici, Keycloak (l'ENT simulé et la connexion « Se connecter avec l'ENT ») tournait au premier plan dans un
terminal : il s'arrêtait quand on fermait le terminal ou qu'on redémarrait la VM.

`./scripts/keycloak-service.sh install` en fait un service systemd, `neorys-keycloak` :

- il démarre tout seul au démarrage de la VM, après le réseau et PostgreSQL ;
- il tourne en arrière-plan, sans occuper de terminal ;
- il redémarre tout seul s'il s'arrête sur une erreur (10 s plus tard) ;
- ses données (comptes, réglages faits dans la console) restent d'un redémarrage à l'autre. Elles sont dans
  `backend/var/keycloak/keycloak-26.8.2/data/h2`, comme avant.

Le service lance le même script qu'avant, `./scripts/keycloak-dev.sh`, avec le compte Linux propriétaire du dépôt.
L'adresse de Keycloak (l'IP de la VM) est figée au moment de l'installation. Au démarrage, la carte réseau peut
ne pas avoir encore son IP. Avec une adresse différente, Keycloak réimporterait les royaumes et perdrait les
réglages faits à la main.

`./scripts/keycloak-dev.sh` reçoit une option `--no-start`. Elle prépare tout (Java, téléchargement, royaumes,
`backend/.env`) sans lancer Keycloak. Si la base NEORYS n'est pas encore prête au démarrage, Keycloak démarre
quand même : seuls les liens des comptes ENT de démonstration ne sont pas réécrits ce jour-là. Ils l'avaient déjà
été lors d'un lancement précédent.

## Installation (à copier-coller)

Arrêter d'abord le Keycloak lancé dans un terminal (Ctrl+C dans ce terminal). Le service refuse de s'installer
tant que le port 8080 est pris.

```bash
cd /opt/NEORYS
git fetch origin
git checkout -B test-vm origin/claude/keycloak-permanent
./scripts/keycloak-service.sh install
```

Le script demande le mot de passe `sudo` (création du service). Il attend que Keycloak réponde, puis affiche
« prêt ». Le premier démarrage prend 20 à 60 secondes.

Si `./scripts/dev.sh` tournait déjà, l'arrêter (Ctrl+C) et le relancer pour qu'il relise `backend/.env` :

```bash
cd /opt/NEORYS && ./scripts/dev.sh
```

L'IP de la VM est détectée toute seule. Pour en imposer une autre :
`KC_HOST=192.168.1.30 ./scripts/keycloak-service.sh install`. Si l'IP de la VM change un jour, relancer
`./scripts/keycloak-service.sh install`.

## Au quotidien

| Besoin | Commande |
|---|---|
| Voir si Keycloak tourne | `./scripts/keycloak-service.sh status` |
| Lire le journal en direct (Ctrl+C pour quitter, Keycloak continue) | `./scripts/keycloak-service.sh logs` |
| Relancer après une mise à jour du code | `./scripts/keycloak-service.sh restart` |
| Repartir des comptes de démonstration (efface les réglages faits dans Keycloak) | `./scripts/keycloak-service.sh reset` |
| Revenir au lancement dans un terminal | `./scripts/keycloak-service.sh uninstall` puis `./scripts/keycloak-dev.sh` |

Après une mise à jour qui modifie les royaumes (`keycloak/*.json`), `restart` suffit : le script voit que les
fichiers ont changé et réimporte tout seul. Il n'y a donc plus besoin de `--reset` dans ce cas. Les commandes
systemd habituelles marchent aussi : `sudo systemctl status neorys-keycloak`,
`journalctl -u neorys-keycloak -f`.

## Tests

1. **Service actif et automatique**
   ```bash
   cd /opt/NEORYS && ./scripts/keycloak-service.sh status
   ```
   Attendu : `active (running)` et `démarrage automatique : enabled`.
2. **Connexion par l'ENT** : sur `http://192.168.1.30:5173`, « Se connecter avec l'ENT », compte `tom`, mot de passe
   `demo`. Tom arrive sur son accueil.
3. **Le terminal n'est plus nécessaire** : fermer tous les terminaux, puis refaire le test 2.
4. **Redémarrage de la VM**
   ```bash
   sudo reboot
   ```
   Une minute après le redémarrage, sans rien lancer pour Keycloak :
   ```bash
   cd /opt/NEORYS && ./scripts/keycloak-service.sh status   # active (running)
   ./scripts/dev.sh                                          # NEORYS, lui, se lance toujours à la main
   ```
   Puis refaire le test 2.
5. **Les données restent** : dans la console `http://192.168.1.30:8080/admin` (admin / admin), royaume `ent-demo`,
   créer un utilisateur `essai`. Lancer `./scripts/keycloak-service.sh restart`, puis vérifier que `essai` est
   toujours là. `./scripts/keycloak-service.sh reset` le fait disparaître : retour aux comptes de démonstration.
6. **Reprise après un arrêt brutal**
   ```bash
   sudo systemctl kill -s KILL neorys-keycloak ; sleep 20 ; ./scripts/keycloak-service.sh status
   ```
   Attendu : de nouveau `active (running)`.

Ces étapes ont été vérifiées dans le conteneur de développement, sans systemd réel : installation, réponse de
Keycloak, données gardées après `restart`, effacées après `reset`, suppression du service. Le démarrage avec la VM
(test 4) ne peut se vérifier que sur la VM.

## Limites

- Keycloak reste en mode développement (`start-dev`, base H2 dans un fichier, admin / admin). C'est adapté à la
  VM de test, pas à la production. En production, il faudra Keycloak en mode `start`, avec PostgreSQL, HTTPS et
  un vrai mot de passe administrateur.
- Seul Keycloak devient permanent. NEORYS (`./scripts/dev.sh`) se lance toujours à la main, comme convenu.
