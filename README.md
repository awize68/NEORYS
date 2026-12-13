# NEORYS

*Intelligence Beyond Learning.* Plateforme intelligente d'apprentissage évolutive.

Ce dépôt contient le **premier noyau fonctionnel** de NEORYS : un PoC sur le chapitre « équations et inéquations du premier degré », conçu pour devenir la base de la plateforme complète.

## État actuel : étape 1, conception

| Livrable | Emplacement |
|---|---|
| Décisions de cadrage et points ouverts | [docs/00-decisions.md](docs/00-decisions.md) |
| Cahier des charges fonctionnel détaillé (6 modules, règles métier) | [docs/01-cahier-des-charges-fonctionnel.md](docs/01-cahier-des-charges-fonctionnel.md) |
| Modèle de données (17 objets métier) | [docs/02-modele-de-donnees.md](docs/02-modele-de-donnees.md) |
| Jeu de données pédagogique, description lisible | [docs/03-jeu-de-donnees.md](docs/03-jeu-de-donnees.md) |
| Scénario de démonstration pas à pas | [docs/04-scenario-demonstration.md](docs/04-scenario-demonstration.md) |
| Pack de chapitre (YAML) | [data/packs/maths-equations-inequations-1/](data/packs/maths-equations-inequations-1/) |
| Données de démonstration (élèves fictifs, traces) | [data/demo/](data/demo/) |
| Vérification du pack et rejeu du scénario | [tools/validate_pack.py](tools/validate_pack.py) |
| Corpus de test : supports d'enseignants fictifs (DOCX, PDF, PPTX) et vérité terrain, 2 chapitres | [data/corpus/](data/corpus/) |
| Proposition provisoire de seuils de maîtrise (littérature, rejeu de sensibilité) | [docs/05-proposition-seuils-maitrise.md](docs/05-proposition-seuils-maitrise.md) |

## Principes

- Le cœur, c'est le **référentiel pédagogique**, le **modèle de l'élève** et les **traces d'apprentissage**. Le tuteur est un service qui les exploite.
- Les calculs et diagnostics sont **déterministes** (SymPy, règles). L'IA propose, explique et extrait ; elle ne corrige pas.
- Tout porte une **provenance** et un **statut de validation** (proposé, validé, à réviser, rejeté).
- Un chapitre est un **pack de données** : ajouter un chapitre ne modifie pas le cœur.

## Vérifier le jeu de données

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
backend/    API FastAPI (étape 2)
frontend/   application React + TypeScript + Tailwind (étape 2)
```

Stack cible : React + TypeScript + Tailwind, Python + FastAPI, PostgreSQL + pgvector, SymPy, Docker Compose. Développement sous Windows 11 + WSL2 (Ubuntu) + Docker Desktop.
