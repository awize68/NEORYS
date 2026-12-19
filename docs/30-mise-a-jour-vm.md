# 30. Mettre à jour la VM de test avec toutes les nouveautés

*Décembre 2026. VM Ubuntu, dépôt dans `/opt/NEORYS`, environnement Python dans `backend/.venv`, sans Docker.*

## Quelle branche prendre

Les branches de travail s'empilent : chaque PR part de la précédente. La dernière contient donc toutes les autres.

```
PR 13 Socle multi-pays (2525tl) → PR 14 Vie de classe + Moodle (qqou18) → PR 15 Capsules et ENT (3ngc7h)
  → PR 16 Contrôles Moodle (rx76v2)   ← branche à prendre : claude/project-thread-rx76v2
```

Quand une nouvelle PR s'ajoute au-dessus, seul le nom de la branche change dans la première commande.

## 1. Récupérer le code

```bash
cd /opt/NEORYS
git status                          # vos fichiers modifiés éventuels (backend/.env n'est pas suivi : il est gardé)
git fetch origin
git checkout -B test-vm origin/claude/project-thread-rx76v2   # branche locale « test-vm » = la branche distante
git log --oneline -3                # le premier commit doit être celui de la dernière PR
```

`checkout -B` remet la branche locale exactement sur la branche distante, même si celle-ci a été réécrite.
Une modification faite à la main dans un fichier suivi par git doit être mise de côté avant (`git stash`).

## 2. Dépendances et base de données

```bash
cd /opt/NEORYS/backend
.venv/bin/pip install -q -r requirements.txt
.venv/bin/alembic upgrade head
cd ../frontend && npm ci --no-audit --no-fund && cd ..
```

## 3. Données de démonstration

**Option A : garder ses données** (rien n'est effacé). `dev.sh` applique les migrations et complète la démo.
Passer directement à l'étape 4.

**Option B : repartir d'une démo complète** (efface la base NEORYS de la VM) :

```bash
cd /opt/NEORYS/backend
IP=$(hostname -I | awk '{print $1}')
.venv/bin/python -m app.cli reset-demo
.venv/bin/python -m app.cli ent-demo-links
.venv/bin/python -m app.cli demo-moodle --tool-url http://$IP:5173   # avant demo-matieres
.venv/bin/python -m app.cli demo-matieres
.venv/bin/python -m app.cli demo-parents
.venv/bin/python -m app.cli demo-absences
.venv/bin/python -m app.cli demo-annales
.venv/bin/python -m app.cli demo-advice
.venv/bin/python -m app.cli demo-geometry
```

## 4. Lancer

```bash
cd /opt/NEORYS
./scripts/keycloak-dev.sh --reset   # 1er terminal : réimporte les royaumes (nouveaux comptes de l'ENT simulé)
./scripts/dev.sh                    # 2e terminal : API (8000) et interface (5173)
```

Pour que Keycloak tourne en permanence (démarrage avec la VM, sans terminal) : `./scripts/keycloak-service.sh install`,
voir [docs/31](31-keycloak-permanent.md). Le premier terminal n'est alors plus nécessaire.

Sans Keycloak, `./scripts/dev.sh` suffit : les comptes locaux restent disponibles. Une fois les royaumes
réimportés, les lancements suivants de Keycloak se font sans `--reset`.

Interface : `http://<IP de la VM>:5173`. Comptes de démonstration, mot de passe `demo` : `martin` (enseignante 3e A),
`ines`, `tom`, `sami` (élèves), `admin`, les parents créés par `demo-parents`, les professeurs de `demo-matieres`.

## 5. Essayer les contrôles Moodle (PR 16)

1. En `martin` : cours 3e A → carte « Préparer un contrôle » → cocher des compétences → « Proposer les questions »
   → modifier → « Valider le contrôle ».
2. Dans un autre terminal :
   ```bash
   cd /opt/NEORYS/backend && .venv/bin/python -m app.cli demo-moodle-quiz
   ```
3. Recharger la page : réussite par compétence, erreurs types, réussite par question (docs/29).

## Vérifier que tout va bien

```bash
cd /opt/NEORYS/backend
.venv/bin/alembic current                  # doit afficher la dernière migration (head)
curl -s http://localhost:8000/api/health   # {"status":"ok"}
.venv/bin/pytest -q -x                     # facultatif : toute la suite de tests (plusieurs minutes)
```
