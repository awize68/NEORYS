# NEORYS

*Intelligence Beyond Learning.* Plateforme intelligente d'apprentissage évolutive.

Ce dépôt contient le **premier noyau fonctionnel** de NEORYS : un PoC sur le chapitre « équations et inéquations du premier degré », conçu pour devenir la base de la plateforme complète.

## État actuel : étapes 3 et 4, analyse des ressources par l'IA

L'application est navigable de bout en bout sur le scénario de démonstration (Inès, Tom, Sami) : tableau de bord enseignant, fiche élève avec le « Pourquoi ? » de chaque état, référentiel, analyse ligne à ligne d'une réponse, et **analyse des ressources** : l'enseignant importe un cours (PDF, Word), l'IA propose notions, compétences, prérequis, erreurs types, méthodes et exercices avec leur passage source, et l'enseignant valide, modifie ou rejette chaque proposition avant qu'elle n'entre dans le référentiel ([docs/06](docs/06-analyse-des-ressources.md)).

| Livrable | Emplacement |
|---|---|
| Décisions de cadrage et points ouverts | [docs/00-decisions.md](docs/00-decisions.md) |
| Cahier des charges fonctionnel détaillé (6 modules, règles métier) | [docs/01-cahier-des-charges-fonctionnel.md](docs/01-cahier-des-charges-fonctionnel.md) |
| Modèle de données (17 objets métier) | [docs/02-modele-de-donnees.md](docs/02-modele-de-donnees.md) |
| Jeu de données pédagogique, description lisible | [docs/03-jeu-de-donnees.md](docs/03-jeu-de-donnees.md) |
| Scénario de démonstration pas à pas | [docs/04-scenario-demonstration.md](docs/04-scenario-demonstration.md) |
| Module 2 : import, extraction IA, validation enseignante, évaluation | [docs/06-analyse-des-ressources.md](docs/06-analyse-des-ressources.md) |
| Pack de chapitre (YAML) | [data/packs/maths-equations-inequations-1/](data/packs/maths-equations-inequations-1/) |
| Données de démonstration (élèves fictifs, traces) | [data/demo/](data/demo/) |
| Corpus de test : supports d'enseignants fictifs (DOCX, PDF, PPTX) et vérité terrain, 2 chapitres | [data/corpus/](data/corpus/) |
| API FastAPI, cœur pédagogique, moteur SymPy, migrations | [backend/](backend/README.md) |
| Application React | [frontend/](frontend/README.md) |

## Démarrage rapide (Windows 11 + WSL2 + Docker Desktop)

1. Installer **Docker Desktop** et activer l'intégration WSL2 (Paramètres › Resources › WSL integration › Ubuntu).
2. Dans un terminal **Ubuntu (WSL)**, cloner le dépôt **dans le système de fichiers Linux** (par exemple `~/code/neorys`), pas dans `/mnt/c/...` : c'est beaucoup plus rapide et le rechargement à chaud fonctionne.
   ```bash
   git clone https://github.com/awize68/neorys.git ~/code/neorys
   cd ~/code/neorys
   docker compose up --build
   ```
3. Ouvrir **http://localhost:5173** et choisir un compte de démonstration (mot de passe `demo`) :

   | Identifiant | Rôle | Ce qu'on voit |
   |---|---|---|
   | `martin` | enseignante (Mme Martin) | tableau de bord de la 3e A, fiches élèves, référentiel |
   | `ines`, `tom`, `sami` | élèves | leur parcours, et « M'exercer » pour envoyer une nouvelle réponse |
   | `admin` | administration | réinitialiser la démo, recharger le pack, journal |

Au premier démarrage, le backend applique les migrations Alembic puis charge le pack et les traces de démonstration. L'API est documentée sur **http://localhost:8000/docs**.

Si le dépôt est malgré tout sous `/mnt/c/...` (dossier Windows), activer la scrutation des fichiers :
```bash
CHOKIDAR_USEPOLLING=true WATCHFILES_FORCE_POLLING=true docker compose up --build
```

Commandes utiles :
```bash
docker compose exec backend python -m pytest                 # tests du backend (base neorys_test)
docker compose exec backend python -m app.cli reset-demo     # remettre la démo à zéro
docker compose exec backend python -m app.cli validate-pack  # vérifier le pack (références + SymPy)
docker compose down -v                                       # tout arrêter et effacer la base
```

## Parcours de démonstration conseillé

1. `martin` › Tableau de bord › **Après séance 1** : trois élèves, trois erreurs différentes, et les décisions du tuteur (I01 pour Inès, E12 pour Tom, V04 pour Sami). Bandeau : C1 n'a pas été observée.
2. Cliquer sur **Inès** › ouvrir la trace LE-A-01 : la ligne 2 est en rouge, M01 reconnue par une transformation fautive.
3. Passer **Après séance 2** puis **3** : C2 passe de « fragile » à « en cours » (pas de maîtrise le jour de la remédiation), puis « maîtrisée ». Bouton **Pourquoi ?** sur C2 : la liste des preuves et la règle.
4. **Référentiel** › C5 : prérequis, erreur type M02, intervention I02, activités discriminantes, question Q5 du contrôle.
5. **Analyser une réponse** : saisir librement des étapes (`3x + 5 = 20`, `3x = 20 + 5`…) et voir le diagnostic en direct.
6. **Ressources** › « Cours — Équations et inéquations » › **Lancer l'analyse IA** : 51 propositions, chacune reliée à son passage (surligné à gauche). Valider l'objectif « résoudre une équation… » (rattaché à C3), modifier puis valider « Image de la balance » (nouvelle notion K14), rejeter un exercice. Le **Référentiel** montre ensuite K14, « validé », provenance IA et passage source.

Sans clé, l'analyse rejoue un enregistrement (`NEORYS_LLM_PROVIDER=offline`). Pour appeler Claude : `ANTHROPIC_API_KEY=... NEORYS_LLM_PROVIDER=anthropic docker compose up`.

## Principes

- Le cœur, c'est le **référentiel pédagogique**, le **modèle de l'élève** et les **traces d'apprentissage**. Le tuteur est un service qui les exploite.
- Les calculs et diagnostics sont **déterministes** (SymPy, règles). L'IA propose, explique et extrait ; elle ne corrige pas.
- Tout porte une **provenance** et un **statut de validation** (proposé, validé, à réviser, rejeté).
- Un chapitre est un **pack de données** : ajouter un chapitre ne modifie pas le cœur.

## Vérifier le jeu de données (outil de conception)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r tools/requirements.txt
python tools/validate_pack.py            # vérifie le pack et rejoue le scénario
python tools/validate_pack.py --write    # régénère data/demo/expected_states.yaml
```

## Structure du dépôt

```
docs/       conception
data/       packs de chapitre et données de démonstration
tools/      outils de conception (validation, rejeu)
backend/    API FastAPI, cœur pédagogique, moteur SymPy, migrations Alembic, tests pytest
frontend/   application React + TypeScript + Vite + Tailwind
docker/     initialisation de PostgreSQL (base de test)
```

Stack cible : React + TypeScript + Tailwind, Python + FastAPI, PostgreSQL + pgvector, SymPy, Docker Compose. Développement sous Windows 11 + WSL2 (Ubuntu) + Docker Desktop.
