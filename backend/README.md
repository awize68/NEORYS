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
    documents.py       module 2 : lecture PDF/DOCX/MD en blocs ancrés (sans IA), vérification des citations
    extraction.py      module 2 : import versionné, extraction IA, rapprochement, décision enseignante, fusion
    extraction_eval.py module 2 : rappel / précision de l'extraction par rapport au pack (ou à une vérité terrain)
  llm/               interface unique LlmProvider, prompts versionnés, sorties validées, journal llm_call
    provider.py        LlmService, OfflineProvider (rejoue data/llm_recordings), RecordingProvider
    anthropic_provider.py  ClaudeProvider : API Claude, sortie structurée par schéma
    repairing.py       base des fournisseurs ouverts : validation, réparation des sorties invalides
    ollama_provider.py     OllamaProvider : Qwen local, schéma dans `format`, think désactivé
    openai_compat_provider.py  OpenAICompatProvider : toute API /chat/completions
  auth/              mot de passe (scrypt) + JWT, rôles admin / teacher / student
  api/               routes : auth, courses (tableau de bord), students, packs (référentiel), analysis, admin,
                     resources (module 2)
alembic/             migrations (0001 : schéma initial ; 0002 : ressources versionnées et extraction)
tests/               pytest
```

Principes appliqués :

- **Traces immuables, données dérivées recalculables.** `recompute_student` efface les analyses, preuves, diagnostics, profils et recommandations d'un élève, puis rejoue ses traces. Le cœur (`StudentTimeline`) est le même que celui qu'on teste sans base.
- **Déterministe d'abord.** Correction, détection des erreurs types, maîtrise et choix du tuteur sont des règles. Le LLM sert à extraire la structure pédagogique des documents (`extract_course_structure`) et à reformuler une explication validée (`explain_intervention_for_student`). Il propose ; il ne décide jamais.
- **L'IA propose, l'enseignant décide.** Les éléments extraits vivent dans `extracted_item`, hors du référentiel : le tuteur et l'analyse des réponses ne les voient pas. Seule une validation de l'enseignant les fusionne dans le référentiel, avec leur provenance (passage source, modèle, version du prompt, appel journalisé).
- **Le chapitre est un pack.** Le cœur ne lit jamais les champs `math` / `expected` d'une activité : seul le moteur de domaine déclaré par le pack les interprète.

## Fournisseur LLM

Variables lues sans préfixe (`LLM_PROVIDER`) ou avec (`NEORYS_LLM_PROVIDER`) ; la forme sans préfixe l'emporte. Guide d'installation : [README racine](../README.md#choisir-le-modèle-de-langage).

| `LLM_PROVIDER` | Comportement |
|---|---|
| `replay` ou `offline` (défaut) | Aucun appel réseau. Rejoue les enregistrements de `data/llm_recordings/` (clé : prompt, version, empreinte du document, et pour l'extraction découpée groupe et morceau) ; sinon le repli du prompt ; sinon un échec explicite. Démo sans clé, CI, tests. |
| `ollama` | Modèle local (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`, défaut `qwen3.5:9b`, repli `qwen3:4b`, `OLLAMA_NUM_CTX` 8192, `OLLAMA_THINK` false, `OLLAMA_ENDPOINT` generate). Schéma JSON passé dans `format` de `/api/generate` (voir README racine sur le bug de `/api/chat` avec Qwen 3.5), réparation des sorties invalides (`LLM_REPAIRS`, 2), extraction découpée. `app/llm/ollama_provider.py`. |
| `openai_compat` | Toute API `/chat/completions` (`OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`, `OPENAI_COMPAT_MODEL`). `response_format` json_schema, repli json_object, même réparation. `app/llm/openai_compat_provider.py`. |
| `anthropic` | API Claude, modèle `NEORYS_ANTHROPIC_MODEL` (défaut `claude-opus-5-5`), réflexion adaptative, effort `NEORYS_ANTHROPIC_EFFORT` (défaut `high`), sortie structurée par schéma JSON, repli serveur en cas de refus. Clé dans `ANTHROPIC_API_KEY` (ou `ant auth login`), jamais dans le dépôt. |

`LLM_TIMEOUT_SECONDS` (1800) borne un appel. `EXTRACTION_STRATEGY` : `auto` (un appel sur tout le document pour Claude ; découpé pour Ollama), `single` ou `focused`. En mode découpé, le document est coupé en le moins de morceaux possible (8 000 caractères au plus, `EXTRACTION_WINDOW_CHARS`), chaque morceau est interrogé par groupe de types (prompts `extract_focused_referentiel`, `_notions`, `_activites`), les résultats sont fusionnés et dédoublonnés ; un appel resté invalide après réparation est sauté et signalé dans `extraction_run.error`. `extraction_run.steps_done / steps_total` suit l'avancement, affiché à l'écran avec le temps écoulé et restant. Les réponses valides sont mises en cache (`LLM_CACHE`, `LLM_CACHE_DIR`, défaut `backend/var/llm_cache`) par empreinte du modèle et de ses réglages, du prompt et du texte envoyé : une réanalyse ne rappelle pas le modèle (`--no-cache` pour forcer). Ollama : `num_predict` plafonné par prompt (3 072 en découpé, 8 192 en un appel ; `OLLAMA_NUM_PREDICT` pour imposer), jetons et réflexion éventuelle comptés à chaque appel.

Chaque appel est journalisé dans `llm_call` (fournisseur, modèle, prompt et version, empreinte de l'entrée, sortie, validité, durée, coût). Une sortie non conforme au schéma, un refus ou une réponse tronquée sont rejetés en bloc.

## Mesurer l'extraction (module 2)

```bash
python -m app.cli eval-extraction                                # rejoue l'enregistrement de référence
python -m app.cli eval-extraction --provider ollama              # Qwen local (OLLAMA_MODEL)
python -m app.cli eval-extraction --provider ollama --model qwen3:4b --record
python -m app.cli eval-corpus --provider ollama --json corpus.json
ANTHROPIC_API_KEY=... python -m app.cli eval-extraction --provider anthropic --record
python -m app.cli eval-extraction autre-cours.pdf --truth verite.yaml --json rapport.json
```

Le rapport donne, pour les compétences, notions, prérequis et erreurs types : le rappel (objets du pack retrouvés), le rappel « lexical seul » (sans le code proposé par l'IA, pour mesurer ce qu'elle apporte), la précision et la liste des éléments nouveaux. `--record` enregistre les réponses du modèle dans `data/llm_recordings/` : elle devient la réponse rejouée par la démo hors ligne.

> L'enregistrement fourni pour `cours-equations.docx` a été **rédigé à la main** (il sert de référence pour la démo et les tests) ; ce n'est pas une sortie de l'API. Le score d'un vrai modèle se mesure avec `--provider ollama`, `openai_compat` ou `anthropic`.

## Lancer sans Docker

Sur Ubuntu, `../scripts/setup-ubuntu.sh` fait tout (voir [README racine](../README.md#sans-docker-vm-ubuntu)), puis `../scripts/dev.sh`. À la main :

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
| `test_llm_local.py` | Ollama et API compatible OpenAI simulés : schéma envoyé, réparation, abandon, erreurs lisibles, repli json_object, variables documentées ; extraction découpée (morceaux, groupes, dédoublonnage, appel sauté, progression) |
| `test_extraction.py` | lecture DOCX/PDF en blocs, citations vérifiées, requête Claude (client simulé), refus rejeté, import idempotent et versionné, rien de non validé dans le référentiel, validation / modification / rejet, fusion avec provenance, élément non sourcé, rechargement du pack |

## Commandes

```bash
python -m app.cli validate-pack [chemin]   # sans base
python -m app.cli load-pack [chemin]       # charge ou met à jour le pack en base
python -m app.cli reset-demo               # efface tout et recharge la démo
python -m app.cli seed-demo --if-empty     # utilisé au démarrage du conteneur
python -m app.cli eval-extraction [doc]    # mesure l'extraction IA (voir plus haut)
alembic revision --autogenerate -m "..."   # nouvelle migration après une modification de app/models
```
