# Backend NEORYS

API Python + FastAPI, PostgreSQL + pgvector, SymPy. Python 3.12.

## Architecture

```
app/
  core/              cœur pédagogique, sans aucune référence à un chapitre
    evidence.py        analyse -> preuves pondérées par compétence (mastery_policy)
    mastery.py         4 états de maîtrise + explication « Pourquoi ? »
    tutor.py           politique du tuteur (choix déterministe dans le catalogue du pack)
    timeline.py        rejeu d'un élève : analyses, preuves, cycle des diagnostics, instantanés par séance
  domain_engines/    moteurs de domaine derrière une interface commune (base.py)
    algebra_linear/    équations et inéquations du 1er degré : équivalence ligne à ligne, mutations fautives
  packs/
    schema.py          schéma Pydantic d'un pack (validation des YAML + objets du domaine)
    yaml_source.py     lecture + validation (références, graphe acyclique, mathématiques)
    loader.py          YAML -> base (versions, « à réviser ») et base -> domaine (pack_from_db)
  models/            SQLAlchemy : les 17 objets métier de docs/02 et leurs tables de liaison
  services/
    pipeline.py        recalcul persistant d'un élève (traces immuables -> données dérivées)
    seed.py            base de démonstration
  llm/               interface unique LlmProvider, prompts versionnés, sorties validées, journal llm_call
  auth/              mot de passe (scrypt) + JWT, rôles admin / teacher / student
  api/               routes : auth, courses (tableau de bord), students, packs (référentiel), analysis, admin
alembic/             migrations (0001 : schéma initial)
tests/               pytest
```

Principes appliqués :

- **Traces immuables, données dérivées recalculables.** `recompute_student` efface les analyses, preuves, diagnostics, profils et recommandations d'un élève, puis rejoue ses traces. Le cœur (`StudentTimeline`) est le même que celui qu'on teste sans base.
- **Déterministe d'abord.** Correction, détection des erreurs types, maîtrise et choix du tuteur sont des règles. Le LLM n'est appelé que pour reformuler une explication validée (`explain_intervention_for_student`) ; aucun vrai fournisseur n'est branché : `NEORYS_LLM_PROVIDER=offline` renvoie le texte du catalogue et journalise l'appel.
- **Le chapitre est un pack.** Le cœur ne lit jamais les champs `math` / `expected` d'une activité : seul le moteur de domaine déclaré par le pack les interprète.

## Lancer sans Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                       # base PostgreSQL locale avec l'extension pgvector
alembic upgrade head
python -m app.cli reset-demo
uvicorn app.main:app --reload
```

## Tests

```bash
python -m pytest
```

Les tests utilisent la base `NEORYS_TEST_DATABASE_URL` (par défaut `neorys_test` sur localhost), la remettent à zéro et la migrent avec Alembic. Sans PostgreSQL, les tests qui en ont besoin sont ignorés et les autres s'exécutent.

| Fichier | Ce qu'il garantit |
|---|---|
| `test_scenario_replay.py` | le cœur reproduit exactement `data/demo/expected_states.yaml` et les annotations des traces (y compris l’état juste après certaines traces) |
| `test_engine.py` | diagnostic ligne à ligne (élève A, M02, droite graduée, contexte, saisie libre) |
| `test_pack.py` | un pack incohérent ou mathématiquement faux est rejeté |
| `test_db_pipeline.py` | migrations, aller-retour YAML -> base -> domaine, versions et « à réviser », état persisté |
| `test_api.py` | connexion, rôles, tableau de bord, fiche élève, « Pourquoi ? », saisie d'une réponse |
| `test_llm.py` | sortie LLM non conforme au schéma rejetée ; prompts versionnés |

## Commandes

```bash
python -m app.cli validate-pack [chemin]   # sans base
python -m app.cli load-pack [chemin]       # charge ou met à jour le pack en base
python -m app.cli reset-demo               # efface tout et recharge la démo
python -m app.cli seed-demo --if-empty     # utilisé au démarrage du conteneur
alembic revision --autogenerate -m "..."   # nouvelle migration après une modification de app/models
```
