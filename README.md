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
| Espace élève : progression par chapitre, résumé de cours vérifié par SymPy | [docs/07-espace-eleve.md](docs/07-espace-eleve.md) |
| Tuteur : vérification ligne par ligne et indices progressifs, sans donner la solution | [docs/08-tuteur-indices.md](docs/08-tuteur-indices.md) |
| Capsules interactives toutes matières : 6 étapes, catalogue de gestes, préparées par l'IA, relues dans « À valider », proposées seulement dans les cas opportuns | [docs/10-capsules-interactives.md](docs/10-capsules-interactives.md) |
| Connexion par l'ENT (Keycloak, GAR), comptes créés sans saisie, traces xAPI pour un futur modèle BKT | [docs/11-connexion-ent-et-traces-xapi.md](docs/11-connexion-ent-et-traces-xapi.md) |
| Capsules et connexion ENT dans la Vie de classe : parents par l'ENT, capsule après un contrôle, « Mes capsules » du dossier Cours | [docs/28-capsules-et-ent-vie-de-classe.md](docs/28-capsules-et-ent-vie-de-classe.md) |
| Contrôles préparés avec NEORYS et passés dans Moodle : proposition argumentée, validation par le prof, import guidé, résultats lus question par question | [docs/29-controles-moodle.md](docs/29-controles-moodle.md) |
| Mettre à jour la VM de test avec toutes les nouveautés (branche, dépendances, démo, lancement) | [docs/30-mise-a-jour-vm.md](docs/30-mise-a-jour-vm.md) |
| Faire tourner Keycloak en permanence sur la VM (service systemd, démarrage automatique) | [docs/31-keycloak-permanent.md](docs/31-keycloak-permanent.md) |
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

## Sans Docker (VM Ubuntu)

Sur une VM ou une machine **Ubuntu 26.04** (ou 24.04), deux scripts remplacent Docker :

```bash
git clone https://github.com/awize68/neorys.git ~/neorys
cd ~/neorys
./scripts/setup-ubuntu.sh   # PostgreSQL + pgvector, venv Python, migrations, démo, dépendances npm
./scripts/dev.sh            # lance l'API (port 8000) et l'interface (port 5173) ; Ctrl+C arrête tout
```

`setup-ubuntu.sh` peut être relancé sans risque : il ne refait que ce qui manque et ne touche pas à un `backend/.env` existant. Il installe par apt `postgresql` (version 18 sur Ubuntu 26.04), `postgresql-18-pgvector`, `python3-venv` (Python 3.14) et `nodejs`/`npm` (Node 22), crée l'utilisateur `neorys` et les bases `neorys` et `neorys_test`, prépare `backend/.venv`, applique les migrations et charge la démo. Script vérifié de bout en bout dans un conteneur Ubuntu 26.04 (deux passages, tests du backend, build du frontend).

La configuration est dans `backend/.env` (copié de [backend/.env.example](backend/.env.example)) : base sur `localhost`, `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL`. Depuis Windows, ouvrir `http://<IP de la VM>:5173` (`hostname -I` dans la VM).

**Mémoire.** Mesuré sur la démo : PostgreSQL environ 130 Mo, l'API environ 140 Mo (un peu plus pendant la lecture d'un PDF), le serveur de développement Vite environ 210 Mo, soit **moins de 0,5 Go pour NEORYS**, plus le système de la VM (environ 0,5 Go pour Ubuntu Server, 2 Go avec un bureau). Une VM de 3 à 4 Go suffit donc ; la mémoire rendue à Windows profite au modèle, qui occupe environ 7 Go avec `qwen3.5:9b` (3 à 4 Go avec `qwen3:4b`).

### Connexion par l'ENT (Keycloak)

Dans un deuxième terminal, `./scripts/keycloak-dev.sh` télécharge Keycloak (une fois), configure `backend/.env` et lance un ENT simulé (comptes fictifs, mot de passe `demo`). Relancer ensuite `./scripts/dev.sh` : l'écran de connexion propose « Se connecter avec l'ENT ». Détails, branchement d'un vrai ENT ou du GAR, et traces xAPI : [docs/11](docs/11-connexion-ent-et-traces-xapi.md). Pour qu'il démarre avec la VM et tourne en arrière-plan : `./scripts/keycloak-service.sh install` ([docs/31](docs/31-keycloak-permanent.md)).

### Où tourne Ollama ?

**Cas 1 : Ollama dans la même VM.** `./scripts/setup-ubuntu.sh --ollama` l'installe et télécharge le modèle de `backend/.env`. Garder `OLLAMA_BASE_URL=http://localhost:11434`. Il faut alors donner à la VM la mémoire du modèle (VM de 8 Go).

**Cas 2 : Ollama sous Windows (installé directement ou dans WSL2), NEORYS dans une VM.** La VM doit joindre Ollama par l'IP de l'hôte Windows. Ollama installé directement sous Windows : variable d'environnement utilisateur `OLLAMA_HOST=0.0.0.0`, relancer Ollama, puis étapes 3 et 4. Ollama dans WSL2 : les quatre réglages.

1. **Ollama écoute sur toutes les interfaces** (dans WSL ; il écoute par défaut sur 127.0.0.1 seulement) :
   ```bash
   sudo systemctl edit ollama
   # ajouter, puis enregistrer :
   # [Service]
   # Environment="OLLAMA_HOST=0.0.0.0:11434"
   sudo systemctl daemon-reload && sudo systemctl restart ollama
   ```
   Sans systemd dans WSL : arrêter Ollama et le relancer avec `OLLAMA_HOST=0.0.0.0:11434 ollama serve`.
2. **WSL en réseau « miroir »**, pour que le port 11434 de WSL soit celui de Windows. Dans `%UserProfile%\.wslconfig` :
   ```ini
   [wsl2]
   networkingMode=mirrored
   ```
   puis `wsl --shutdown` dans PowerShell et rouvrir WSL. À défaut (Windows 10 ou ancienne version de WSL), rediriger le port, à refaire après chaque redémarrage car l'IP de WSL change :
   ```powershell
   $ip = (wsl hostname -I).Split(" ")[0]
   netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=11434 connectaddress=$ip connectport=11434
   ```
3. **Pare-feu Windows** (PowerShell en administrateur) :
   ```powershell
   New-NetFirewallRule -DisplayName "Ollama 11434" -Direction Inbound -Protocol TCP -LocalPort 11434 -Action Allow -Profile Any
   # en mode miroir, le pare-feu Hyper-V de WSL filtre aussi les entrées :
   New-NetFirewallHyperVRule -Name Ollama -DisplayName "Ollama 11434" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 11434
   ```
4. **Dans la VM**, trouver l'IP de l'hôte, tester, puis la reporter dans `backend/.env` :
   ```bash
   ip route | awk '/default/ {print $3}'          # passerelle : l'hôte (Hyper-V), ou la box (VM en pont)
   curl http://10.0.2.2:11434/api/tags             # VirtualBox en NAT : l'hôte est toujours 10.0.2.2
   curl http://<IP Wi-Fi ou Ethernet de Windows>:11434/api/tags   # VM en pont : IP donnée par `ipconfig`
   ```
   **Le `ping` passe mais `curl` reste sans réponse ?** C'est presque toujours le pare-feu de Windows : il laisse passer le ping mais bloque le port 11434, surtout si le réseau Wi-Fi est classé « Public ». Créer la règle de l'étape 3 avec `-Profile Any` (Ollama installé directement sous Windows : la première commande suffit ; Ollama dans WSL : les deux), puis vérifier qu'Ollama écoute sur toutes les interfaces : `netstat -ano | findstr 11434` doit montrer `0.0.0.0:11434` (sinon variable `OLLAMA_HOST=0.0.0.0` côté Windows, puis relancer Ollama).
   La bonne adresse est celle qui renvoie la liste des modèles (JSON avec `qwen3.5:9b`). Puis `OLLAMA_BASE_URL=http://<cette IP>:11434` dans `backend/.env`, et relancer `./scripts/dev.sh`.

Pour vérifier depuis NEORYS : `cd backend && .venv/bin/python -m app.cli eval-extraction --provider ollama`.

## Parcours de démonstration conseillé

1. `martin` › Tableau de bord › **Après séance 1** : trois élèves, trois erreurs différentes, et les décisions du tuteur (I01 pour Inès, E12 pour Tom, V04 pour Sami). Bandeau : C1 n'a pas été observée.
2. Cliquer sur **Inès** › ouvrir la trace LE-A-01 : la ligne 2 est en rouge, M01 reconnue par une transformation fautive.
3. Passer **Après séance 2** puis **3** : C2 passe de « fragile » à « en cours » (pas de maîtrise le jour de la remédiation), puis « maîtrisée ». Bouton **Pourquoi ?** sur C2 : la liste des preuves et la règle.
4. **Référentiel** › C5 : prérequis, erreur type M02, intervention I02, activités discriminantes, question Q5 du contrôle.
5. **Analyser une réponse** : saisir librement des étapes (`3x + 5 = 20`, `3x = 20 + 5`…) et voir le diagnostic en direct.
6. **Ressources** › « Cours — Équations et inéquations » › **Lancer l'analyse IA** : 51 propositions, chacune reliée à son passage (surligné à gauche). Valider l'objectif « résoudre une équation… » (rattaché à C3), modifier puis valider « Image de la balance » (nouvelle notion K14), rejeter un exercice. Le **Référentiel** montre ensuite K14, « validé », provenance IA et passage source.

Sans fichier `.env`, l'analyse rejoue un enregistrement (`LLM_PROVIDER=replay`) : la démo marche sans modèle ni réseau. Pour faire travailler un vrai modèle, voir ci-dessous.

## Choisir le modèle de langage

La configuration se fait dans un fichier `.env` à la racine du dépôt (jamais committé) : `cp .env.example .env`, puis `docker compose up`. Quatre voies, interchangeables :

| `LLM_PROVIDER` | Pour qui | Coût |
|---|---|---|
| `replay` | démo, tests, CI : rejoue `data/llm_recordings/` | gratuit, sans réseau |
| `ollama` | **Qwen en local** sur le PC, aucune donnée ne sort | gratuit, lent sur CPU |
| `openai_compat` | une API compatible OpenAI (offre gratuite, LM Studio, serveur d'école…) | selon le service |
| `anthropic` | API Claude (`ANTHROPIC_API_KEY`) | payant |

### Voie 1 : Qwen en local avec Ollama (recommandé pour commencer)

Sur un portable sans carte graphique dédiée (une puce Intel UHD n'est pas utilisée par Ollama), le modèle tourne **sur le processeur**. Il faut donc un petit modèle et de la patience.

1. **Installer Ollama sous Windows, nativement** (pas dans Docker : on économise la mémoire de WSL2). Télécharger l'installateur sur [ollama.com/download](https://ollama.com/download) ; Ollama démarre tout seul dans la barre des tâches et écoute sur le port 11434.
2. Dans **PowerShell**, télécharger le modèle et vérifier :
   ```powershell
   ollama pull qwen3.5:9b
   ollama run qwen3.5:9b "Dis bonjour en une phrase." --think=false
   curl.exe http://localhost:11434/api/tags
   ```
3. Dans `.env` : `LLM_PROVIDER=ollama`, `OLLAMA_MODEL=qwen3.5:9b`, `OLLAMA_BASE_URL=http://host.docker.internal:11434` (le conteneur joint ainsi l'Ollama de Windows), puis `docker compose up`.
4. Vérifier que le backend voit Ollama :
   ```bash
   docker compose exec backend python -c "import httpx; print(httpx.get('http://host.docker.internal:11434/api/tags').text)"
   ```
   Si la connexion est refusée : dans Windows, définir la variable d'environnement utilisateur `OLLAMA_HOST=0.0.0.0`, quitter Ollama (icône de la barre des tâches) et le relancer.

**Quel modèle selon la machine.** Les tailles sont celles des versions quantifiées par défaut d'Ollama ; à vérifier avec `ollama list` après téléchargement.

| Machine | Modèle conseillé | Mémoire utilisée | Usage |
|---|---|---|---|
| Cas général, 14 Go de RAM et plus | `qwen3.5:9b` | environ 7 Go avec un contexte de 8192 | **défaut** |
| Machine modeste (8 Go de RAM, CPU lent) | `qwen3:4b` | environ 3 à 4 Go | repli, deux fois plus rapide, moins juste |
| Carte graphique 8 à 12 Go | `qwen3.5:9b` | dans la mémoire vidéo | rapide |
| Carte graphique 24 Go et plus | `qwen3:32b` | dans la mémoire vidéo | proche d'un grand modèle |

Avec 14 Go de RAM partagés entre Windows, Docker (WSL2) et PostgreSQL, fermer les applications lourdes pendant une analyse, et passer à `qwen3:4b` si la machine sature (`OLLAMA_MODEL=qwen3:4b`). On peut plafonner la mémoire de WSL2 dans `%UserProfile%\.wslconfig` (`[wsl2]` puis `memory=6GB`) pour en laisser à Ollama.

**Ce qui change avec un petit modèle.** Le mode « thinking » de Qwen3 est désactivé (`OLLAMA_THINK=false`) et le contexte fixé à 8192 jetons. L'extraction est **découpée** : le document est coupé en le moins de morceaux possible (un seul jusqu'à 8 000 caractères) et chaque morceau est interrogé quatre fois (objectifs, compétences et prérequis ; définitions et notions ; erreurs types ; méthodes, exemples et exercices), avec un schéma JSON restreint passé à Ollama. Une réponse qui ne respecte pas le schéma est renvoyée au modèle avec la liste des erreurs, deux fois au plus ; si elle reste invalide, ce morceau est sauté et signalé. Le cours de démonstration demande 4 appels, le corpus complet 40. Sur CPU, compter **plusieurs minutes par appel** (mesuré avec `qwen3.5:9b` sur un portable sans carte graphique : 910 s pour les 4 appels du cours de démo) : l'analyse tourne en tâche de fond et l'écran affiche « appel 2 sur 4 », le temps écoulé et le temps restant estimé. `LLM_TIMEOUT_SECONDS` (1800 par défaut) borne la durée d'un appel.

**Aller plus vite sur CPU.**
- **Cache** : une réponse valide est gardée (`backend/var/llm_cache`), repérée par le modèle, le prompt et le texte du morceau. Relancer l'analyse, réimporter le même document ou refaire une évaluation ne rappelle pas le modèle (`--no-cache` pour forcer, `LLM_CACHE=false` pour désactiver).
- **Préfixe commun** : consigne, référentiel et document sont en tête du prompt, la demande propre à chaque groupe à la fin. Les quatre appels d'un morceau commencent donc par le même texte et Ollama ne le recalcule pas : garder `OLLAMA_NUM_PARALLEL=1` (défaut) et ne pas changer `OLLAMA_NUM_CTX` entre deux analyses, ce qui rechargerait le modèle. Mesuré sur un serveur simulé : environ 37 % de jetons à calculer en moins sur le corpus (15 800 au lieu de 25 200), 4 appels au lieu de 6 pour le cours de démo ([docs/06](docs/06-analyse-des-ressources.md)).
- **Réponses plafonnées** : 3 072 jetons au plus par appel (`OLLAMA_NUM_PREDICT` pour changer), ce qui coupe un modèle qui boucle. Une réponse coupée n'est pas relancée : ses éléments complets sont gardés et l'évaluation le signale.
- **Réflexion coupée et contrôlée** : `think: false` est envoyé à chaque appel ; si le modèle renvoie malgré tout un raisonnement, `eval-extraction` affiche un avertissement. La ligne « Appels : … jetons envoyés …, reçus … » en fin d'évaluation donne le coût réel sur votre machine.
- **Un seul appel par document** (option) : `EXTRACTION_STRATEGY=single` avec `OLLAMA_NUM_CTX=16384`. Le document n'est lu qu'une fois, mais toute la réponse (une cinquantaine d'éléments) sort d'un bloc : plus fragile avec un 9B. À comparer chez vous : `eval-extraction --provider ollama --strategy single` puis `--strategy focused`.

**Qwen 3.5 et le schéma JSON.** Avec la famille Qwen 3.5 et la réflexion désactivée, plusieurs versions d'Ollama ignorent le schéma passé dans `format` sur `/api/chat`, alors qu'elles le respectent sur `/api/generate` ([ollama#14645](https://github.com/ollama/ollama/issues/14645), corrigé d'après les rapports vers la version 0.31.2). NEORYS appelle donc `/api/generate` par défaut (`OLLAMA_ENDPOINT=generate`) ; une réponse qui ne serait malgré tout pas du JSON valide est renvoyée au modèle pour correction. Version d'Ollama : `ollama --version`.

**Plus tard (non implémenté).** `bge-m3` (plongements de 1 024 dimensions, déjà présent sur certains postes) remplira la colonne `resource_chunk.embedding` (pgvector) pour la recherche sémantique dans les ressources ; la vision de `qwen3.5:9b` servira à lire les PDF scannés, aujourd'hui refusés avec un message clair.

### Voie 2 : une API compatible OpenAI

Si le local est trop lent, n'importe quel service qui expose `/chat/completions` convient. Plusieurs proposent un accès gratuit limité (conditions et quotas à vérifier sur leur site) : Groq (`https://api.groq.com/openai/v1`), OpenRouter (`https://openrouter.ai/api/v1`, modèles marqués « free »), Mistral (`https://api.mistral.ai/v1`), Google AI Studio (`https://generativelanguage.googleapis.com/v1beta/openai`). LM Studio ou l'API `/v1` d'Ollama marchent aussi.

```ini
LLM_PROVIDER=openai_compat
OPENAI_COMPAT_BASE_URL=https://api.groq.com/openai/v1
OPENAI_COMPAT_API_KEY=votre-cle
OPENAI_COMPAT_MODEL=nom-du-modele-chez-ce-service
EXTRACTION_STRATEGY=focused   # conseillé si le modèle est petit (moins de 30 milliards de paramètres)
```

La sortie structurée passe par `response_format` (schéma JSON) ; si le service ne le connaît pas, NEORYS se replie sur le mode JSON simple avec le schéma dans la consigne. Attention : avec un service en ligne, le contenu des documents analysés lui est envoyé.

### Mesurer la qualité de l'extraction

```bash
docker compose exec backend python -m app.cli eval-extraction --provider ollama              # cours de démo, 4 appels
docker compose exec backend python -m app.cli eval-extraction --provider ollama --model qwen3:4b
docker compose exec backend python -m app.cli eval-corpus --provider ollama --json /tmp/corpus.json   # 10 documents, 40 appels
docker compose exec backend python -m app.cli eval-corpus --provider openai_compat
```

L'avancement s'affiche appel par appel. `--record` enregistre les réponses dans `data/llm_recordings/` : elles seront ensuite rejouées par `LLM_PROVIDER=replay`, ce qui permet de refaire une démo sans attendre le modèle.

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
