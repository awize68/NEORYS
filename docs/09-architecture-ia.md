# NEORYS — Comment relier LLM, RAG, recommandation et agent

*Décembre 2026. Proposition d'architecture du moteur IA, ancrée dans le code des PR 2 à 6. Démo exécutable : [`tools/demo_moteur_ia.py`](../tools/demo_moteur_ia.py).*

## 1. L'idée en une phrase

**Chaque brique a un seul métier, et aucune ne fait celui d'une autre.** SymPy et le moteur de maîtrise disent ce qui est vrai ; la recommandation choisit ce qu'on fait ensuite ; le RAG apporte le passage du cours validé qui le justifie ; le LLM met le tout en mots pour l'élève ; l'agent enchaîne ces étapes dans un ordre fixé par le code.

| Brique | Son métier | Ce qu'elle n'a pas le droit de faire | Coût sur ton PC |
|---|---|---|---|
| **Moteur de domaine** (SymPy, `domain_engines/`) | Dire si une ligne est juste, trouver la rupture, reconnaître l'erreur type | — | millisecondes |
| **Modèle de l'élève** (`core/timeline.py`, `evidence.py`, `mastery.py`) | Preuves, diagnostics, états de maîtrise | Être modifié à la main (RG-M4-07) | millisecondes |
| **Recommandation** (`core/tutor.py` + nouvelle couche progression) | Choisir l'activité ou l'intervention suivante, dans le catalogue validé, avec une justification | Sortir du catalogue (RG-M5-07) | millisecondes |
| **RAG** (bge-m3 + pgvector) | Retrouver les passages des ressources **validées** qui parlent d'une notion, d'une erreur, d'une question | Inventer un contenu ; lire une ressource non validée | ~0,1 à 1 s par requête |
| **LLM local** (qwen3.5:9b via `LlmService`) | Rédiger, reformuler, extraire, classer un texte libre dans une liste fermée | Corriger (RG-T05), choisir l'action (RG-M5-07), donner la solution | **minutes** |
| **Agent / orchestrateur** | Recevoir la demande, appeler les briques dans l'ordre, journaliser, répondre | Décider seul de son plan (le cahier des charges exclut l'« agent autonome multi-outils », §1.2) | négligeable |

Conséquence directe pour un CPU lent : **le chemin normal d'une demande élève fait 0 appel au LLM.** Le LLM n'intervient qu'à la demande (bouton « Explique autrement »), ou à froid, en lot, pour préparer des textes que le professeur valide.

## 2. Le schéma

```mermaid
flowchart LR
    E[Élève : réponse + question libre] --> A

    subgraph A[Orchestrateur borné — plan fixé par le code]
      direction TB
      R1[1. Router l'intention<br/>règles puis bge-m3] --> R2[2. Analyser<br/>SymPy]
      R2 --> R3[3. Choisir l'indice / l'action<br/>règles du pack]
      R3 --> R4[4. Sourcer<br/>RAG]
      R4 --> R5[5. Rédiger<br/>LLM optionnel + garde-fous]
      R5 --> R6[6. Tracer<br/>LearningEvent, HintRequest, LlmCall, AuditLog]
    end

    R2 -.-> DE[(Moteur de domaine)]
    R3 -.-> PK[(Pack validé :<br/>échelles d'indices, catalogue)]
    R4 -.-> VX[(ResourceChunk.embedding<br/>pgvector 1024 dim.<br/>+ ReferentialSource)]
    R5 -.-> LLM[(LlmService<br/>qwen3.5:9b)]

    A --> S[Réponse : indice + « Voir le cours § 2 »]
    R6 --> P[pipeline.recompute_student]
    P --> M[Maîtrise / diagnostics]
    M --> REC[Recommandation<br/>remédiation puis progression]
    REC --> T{Mode validation<br/>enseignant ?}
    T -- oui --> PROF[File du professeur]
    T -- non --> S2[Exercice suivant + « Pourquoi ? »]
```

Deux boucles, à ne pas confondre :

- **la boucle courte** (pendant que l'élève écrit) : indice, source, éventuellement reformulation. Rien ne change dans le modèle de l'élève sauf la trace de l'indice demandé ;
- **la boucle longue** (quand l'élève enregistre une réponse) : trace → preuves → maîtrise et diagnostics → recommandation. Elle existe déjà (`services/pipeline.py`) ; on y ajoute seulement la couche « progression ».

## 3. Les interfaces Python

Même principe que `LlmProvider` (D10, RG-T08) : une interface, plusieurs implémentations, un mode hors ligne pour les tests et la démo.

### 3.1 Plongements — `app/ai/embeddings.py`

```python
class Embedder(Protocol):
    model_id: str                      # « bge-m3 » : stocké avec chaque vecteur
    def embed(self, texts: list[str]) -> list[list[float]]: ...

class OllamaEmbedder:                  # POST {OLLAMA}/api/embed {"model": "bge-m3", "input": [...]}
    ...                                # → {"embeddings": [[...1024 floats...], ...]}

class LexicalEmbedder:                 # repli sans modèle : tests, CI, démo hors ligne
    ...
```

bge-m3 produit des vecteurs de dimension 1024 : c'est exactement `EMBEDDING_DIM` dans `models/referential.py`, et la colonne `resource_chunk.embedding vector(1024)` existe déjà dans la migration initiale. L'image Docker de la base est déjà `pgvector/pgvector:pg16`. **Il n'y a pas de migration à écrire pour démarrer.**

### 3.2 Recherche — `app/ai/retrieval.py`

```python
@dataclass
class Passage:
    chunk_id: UUID
    resource_title: str
    anchor: str | None                 # § du cours, pour le lien « Voir le cours »
    text: str
    score: float
    found_by: Literal["link", "vector"]   # lien validé par le prof, ou similarité

@dataclass
class Scope:
    course_id: UUID                    # jamais les ressources d'un autre cours
    competencies: list[str] = ()       # filtre optionnel
    misconception: str | None = None

class Retriever(Protocol):
    def for_object(self, object_type: str, code: str, scope: Scope, k: int = 3) -> list[Passage]: ...
    def search(self, query: str, scope: Scope, k: int = 3) -> list[Passage]: ...
```

Recherche **hybride, structure d'abord** :

1. `for_object("misconception", "M01")` lit d'abord `referential_source` : quand le professeur a validé un élément extrait, le lien vers son passage source a été créé (module 2). C'est gratuit et exact.
2. S'il n'y a pas de lien (ou pour une question libre), recherche vectorielle `ORDER BY embedding <=> :q LIMIT k`, **filtrée** sur les ressources `processing_status = 'validated'` du cours.
3. On renvoie toujours la provenance (`found_by`, ressource, ancre) : la source est affichée à l'élève et au professeur (RG-T01).

La requête vectorielle est construite **par le code à partir du diagnostic** (« M01 : transposer un terme sans changer son signe… »), pas avec la phrase de l'élève. Elle est plus précise et ne dépend pas de l'orthographe.

### 3.3 Recommandation — `app/core/recommender.py`

```python
@dataclass
class Recommendation:
    kind: Literal["verify_hypothesis", "intervention", "escalate", "progress", "consolidate"]
    activity: str | None
    intervention: str | None
    competency: str | None
    rule: str                          # « tutor_policy#2 », « progress#1 »… (journal, RG-T09)
    rationale: str                     # le texte du bouton « Pourquoi cet exercice ? »

class Recommender:
    def next(self, pack: Pack, tl: StudentTimeline, mastery: dict[str, str]) -> list[Recommendation]:
        remediation = tutor.recommend(pack, tl.diags, tl.tried, tl.done_activities)   # existe déjà
        if remediation:
            return remediation                       # une difficulté ouverte passe avant tout
        return progression(pack, mastery, tl.done_activities)                         # à écrire
```

La **couche remédiation** existe (`core/tutor.py`, RG-M5-02 à 06). Ce qui manque, c'est la **couche progression** : quand aucun diagnostic n'est ouvert, quel exercice ensuite ? Proposition déterministe et explicable :

- prendre les compétences dans l'ordre du graphe `requires` (`topo_rank`, déjà écrit) ;
- ignorer celles qui sont maîtrisées et celles dont une compétence requise n'est pas au moins « en cours » ;
- parmi les activités non faites dont c'est la compétence principale, prendre la difficulté adaptée à l'état (fragile ou non observée → 1, en cours → 2, puis activité discriminante pour viser « maîtrisée ») ;
- écrire la justification avec les mêmes données.

Plus tard, avec de vraies traces, on pourra remplacer le score par un modèle appris (BKT, IRT…) **sans changer l'interface**, et en gardant la justification.

### 3.4 Rédaction — le LLM, derrière `LlmService` (existe)

Rien de nouveau dans `app/llm/provider.py`. On ajoute un prompt versionné dans `app/llm/prompts.py` :

```python
class SourcedExplanation(BaseModel):
    text: str = Field(max_length=800)
    cited_chunks: list[str]            # identifiants des passages utilisés : doivent être parmi ceux fournis

Prompt(id="explain_with_sources", version=1,
       template="Indice validé : {hint}\nPassages du cours (seule source autorisée) :\n{passages}\n…",
       output_model=SourcedExplanation, offline=lambda v: {"text": v["hint"], "cited_chunks": []})
```

Garde-fous **par le code**, après la réponse (une sortie qui échoue est jetée et l'élève garde le texte du pack) :

- `rephrasing_is_safe` (existe) : aucun nombre absent de l'indice d'origine ;
- `cited_chunks ⊆ passages fournis` ;
- nouveau : **contrôle de fuite de solution** par le moteur de domaine : si le texte contient la solution attendue de l'exercice (`Analysis.expected_solution`), il est refusé.

### 3.5 Orchestrateur — `app/agent/orchestrator.py`

```python
class Intent(StrEnum):
    POURQUOI_FAUX = "pourquoi_faux"; BLOQUE = "bloque"; DEFINITION = "definition"
    DEMANDE_SOLUTION = "demande_solution"; HORS_SUJET = "hors_sujet"

@dataclass
class TutorReply:
    text: str
    hint: Hint | None
    sources: list[Passage]
    provenance: dict                   # pack / ai (modèle, version du prompt)
    trace: list[ToolCall]              # chaque étape, pour le panneau « décision du tuteur »

class TutorAgent:
    tools: dict[str, Tool]             # analyze, next_hint, retrieve, rephrase, recommend
    PLANS: dict[Intent, list[str]] = {
        Intent.POURQUOI_FAUX:    ["analyze", "next_hint", "retrieve", "rephrase?"],
        Intent.BLOQUE:           ["analyze", "next_hint", "retrieve"],
        Intent.DEMANDE_SOLUTION: ["analyze", "next_hint", "retrieve"],   # jamais la solution : l'indice suivant
        Intent.DEFINITION:       ["retrieve", "rephrase?"],
        Intent.HORS_SUJET:       [],                                     # message fixe, retour à l'exercice
    }
    def handle(self, ctx: StudentContext, message: str | None) -> TutorReply: ...
```

C'est un agent au sens « il appelle des outils », mais son **plan est une table écrite dans le code**. Le LLM ne choisit jamais l'outil. Le seul endroit où un modèle intervient dans le routage, c'est le classement d'un message libre dans une **liste fermée** d'intentions : d'abord des règles (gratuites), puis la similarité bge-m3 avec des exemples de phrases par intention, puis « bloqué » par défaut. Pas de qwen ici : trop lent pour un clic.

## 4. Parcours d'une demande, de bout en bout

Inès travaille sur E01 (`3x + 5 = 20`). Elle écrit `3x = 20 + 5`, puis tape « pourquoi c'est faux ? ».

| # | Étape | Code | Appels LLM |
|---|---|---|---|
| 1 | L'interface envoie `POST /api/tutor/ask` {activité, lignes, message, attempt_id} | `api/tutor.py` (nouvelle route, à côté de `/hints`) | 0 |
| 2 | Routage : la règle `pourquoi|faux|erreur` → `POURQUOI_FAUX` | `agent/router.py` | 0 |
| 3 | SymPy : ensembles {5} puis {25/3}, rupture ligne 1 ; la mutation `move_term_keep_sign` reproduit la ligne → **M01** | `domain_engines/algebra_linear/engine.py` | 0 |
| 4 | Échelle H-M01 : 1er indice demandé → niveau 1 « Relance » (texte du pack) | `core/hints.next_hint` | 0 |
| 5 | Source : `referential_source` de M01 → passage « § 2. Transformer une équation » ; sinon recherche vectorielle avec la description de M01 | `ai/retrieval.py` | 0 (1 plongement) |
| 6 | Réponse : indice + lien « Voir le cours § 2 » ; bouton « Explique autrement » | — | 0 |
| 7 | *Si* elle clique : `explain_with_sources` (qwen), garde-fous, sinon texte du pack | `LlmService.run` | 1, à la demande |
| 8 | Traces : `HintRequest`, `AuditLog`, `LlmCall` | existant | — |
| 9 | Elle corrige et enregistre : `LearningEvent` → `recompute_student` → preuves, M01 « ouvert », C2 « fragile » | `services/pipeline.py` | 0 |
| 10 | Recommandation : diagnostic ouvert, confiance moyenne → activité discriminante de M01 (RG-M5-02) ; plus tard, sans diagnostic, la couche progression propose E02 avec sa justification | `core/recommender.py` | 0 |
| 11 | Mode validation enseignant (F5.6) : la `Recommendation` naît `proposed` et attend le professeur | `models/learning.Recommendation` (existe) | 0 |

Si Inès écrit « donne-moi la réponse », le plan est le même : elle reçoit l'indice **suivant** de l'échelle, précédé de « Je ne donne pas la solution, mais je t'aide à la trouver ». Tu peux le voir dans la démo.

## 5. Économiser le LLM : « préparer à froid, servir à chaud »

Avec ~6 min par appel, le LLM ne peut pas être sur le chemin d'un clic d'élève. Trois règles :

1. **Pré-générer en lot, faire valider, puis servir.** La nuit (ou quand le prof importe un cours), un lot génère pour chaque indice de niveau 1 à 3 et chaque intervention une ou deux reformulations. Elles naissent `proposé` avec la provenance `ai` ; le prof les valide dans l'écran du module 2. En classe, l'élève reçoit une reformulation **validée**, servie instantanément depuis la base. C'est le même circuit que l'extraction : « l'IA propose, le professeur valide ».
2. **Le cache existe déjà** (`LlmService._cache_path`) : même prompt, même version, même texte → aucune régénération.
3. **bge-m3 fait le travail de tri**, pas qwen. Un plongement coûte une fraction de seconde ; le cours entier (une cinquantaine de passages) s'indexe en une à deux minutes au plus, une seule fois par version de ressource (estimation à mesurer sur ton PC à l'étape 1).

## 6. Où chaque brique se branche

| Fichier | Changement |
|---|---|
| `backend/app/config.py` | `NEORYS_EMBED_PROVIDER` (`ollama` / `lexical`), `NEORYS_EMBED_MODEL=bge-m3` (même `ollama_base_url`) |
| `backend/app/ai/embeddings.py` | **nouveau** : `Embedder`, `OllamaEmbedder`, `LexicalEmbedder` |
| `backend/app/services/indexing.py` | **nouveau** : `index_resource(db, resource)` remplit `ResourceChunk.embedding` |
| `backend/app/services/extraction.py` (création des `ResourceChunk`, l. 116) | appeler `index_resource` après l'import |
| `backend/app/packs/loader.py` (`_load_course_resource`) | idem pour le cours du pack |
| `backend/app/ai/retrieval.py` | **nouveau** : `Retriever` hybride (`referential_source` puis pgvector) |
| `backend/app/core/recommender.py` | **nouveau** : enveloppe `tutor.recommend` + couche progression |
| `backend/app/services/pipeline.py` (`_sync_recommendations`) | appeler `Recommender.next` au lieu de `recommend` |
| `backend/app/llm/prompts.py` | prompt `explain_with_sources` v1 |
| `backend/app/core/hints.py` | garde-fou « fuite de solution » à côté de `rephrasing_is_safe` |
| `backend/app/agent/` | **nouveau** : `router.py`, `orchestrator.py` |
| `backend/app/api/tutor.py` | `POST /api/tutor/ask` ; `/hints` garde son comportement |
| `frontend/src/components/HintCard.tsx` | lien « Voir le cours § … » sous l'indice |

## 7. Ordre de construction proposé

Chaque étape est utile seule et se teste sans modèle (mode `lexical` / rejeu).

1. **RAG (bge-m3)**, 2 à 3 jours. `Embedder`, indexation des `ResourceChunk`, `Retriever`, commande `neorys index-resources`. *Fini quand* : pour chaque erreur type et compétence du pack, le bon § du cours est dans les 3 premiers résultats (mesure rappel@3, sur le pack et sur le corpus de la PR 3), et l'indice affiche « Voir le cours ».
2. **Recommandation progression**, 2 jours. `Recommender`, couche progression, bouton « Pourquoi cet exercice ? ». *Fini quand* : le scénario de démonstration rejoué donne les mêmes décisions qu'avant tant qu'un diagnostic est ouvert, et une suite cohérente ensuite (tests dans `test_scenario_replay.py`).
3. **Rédaction sourcée + lot de pré-génération**, 2 à 3 jours. Prompt `explain_with_sources`, garde-fous, lot nocturne, écran de validation. *Fini quand* : aucune reformulation ne contient de nombre nouveau ni la solution, sur tout le pack.
4. **Orchestrateur + `/api/tutor/ask`**, 2 jours. Routeur, plans, panneau « décision du tuteur » côté prof.
5. **Plus tard** : modèle appris pour la recommandation, quand il y aura des traces réelles.

Je propose de commencer par l'étape 1 : elle ne dépend de rien, l'infrastructure (pgvector, colonne, chunks) est déjà là, et elle rend tout le reste traçable.

## 7 bis. État d'avancement

**Étape 1 (RAG) : faite.**

- `app/ai/embeddings.py` : `Embedder`, `OllamaEmbedder` (bge-m3 sur `OLLAMA_BASE_URL`, `/api/embed`, par lots ; après une panne, pas de nouvel essai pendant 5 min pour ne pas ralentir les indices), `LexicalEmbedder` (repli sans modèle, 1024 dimensions).
- Migration 0005 : `resource_chunk.embedding_model`, pour ne jamais comparer des vecteurs de deux modèles.
- `app/services/indexing.py` : plongement de chaque passage, précédé du titre de sa section. Appelé au chargement du cours du pack et en tâche de fond après l'import d'une ressource ; jamais bloquant.
- `app/ai/retrieval.py` : `Retriever.for_object("misconception" | "competency" | "concept", code)`. Liens du référentiel d'abord (erreur type → compétences → notions et fiches méthodes → `document#ancre`, plus `referential_source`), classés puis complétés par pgvector. Périmètre : cours du pack et ressources **validées** du cours. Un passage qui contient l'exercice même de l'élève est écarté (le cours résout `3x + 5 = 20` en exemple : il ne doit pas apparaître sous E01).
- Indices : `details.sources` dans `POST /api/tutor/hints` et `/hints/preview` ; l'interface affiche « Voir le cours : § … » (repliable). Les sources sont enregistrées avec l'indice : le professeur les voit.
- Ancres du cours corrigées : `{#2-transformations}` est repris tel quel.

Commandes :

```bash
python -m app.cli index-resources              # plonge les passages pas encore indexés par le modèle courant
python -m app.cli index-resources --force      # tout recalculer (après changement de modèle)
python -m app.cli eval-retrieval --embed ollama   # rappel@3 de la similarité seule, sur le cours du pack
```

Mesure hors ligne (repli lexical) : rappel@3 100 %, MRR 0,96 sur 14 requêtes. C'est une mesure indulgente (chaque erreur type a 2 à 4 sections attendues) : elle sert surtout à comparer bge-m3 au repli lexical sur ton PC, et à repérer une régression.

**Étape 2 (recommandation) : faite.**

- `app/core/recommender.py` : `next_step(pack, mastery, done, recos)`. Remédiation ouverte d'abord (activité discriminante, puis activités et vérification de l'intervention en cours), puis progression : compétence la plus en amont non maîtrisée dont les compétences requises sont au moins « en cours » ; difficulté 1 pour « non observée » ou « fragile », 2 pour « en cours », et une activité **discriminante** en priorité quand la compétence est « en cours » (la maîtrise exige une preuve forte). Les activités de remédiation et de vérification restent réservées aux interventions.
- Deux justifications : pour le professeur (codes, règle `progress#1`, états) et pour l'élève (sans code ni hypothèse de difficulté).
- **Remontée aux classes précédentes** (`prereq#1`, `prereq#2`). Quand l'élève bloque sur une compétence (« fragile » avec au moins deux erreurs parmi ses dernières preuves), le moteur remonte vers les prérequis de 5e ou de 4e de cette compétence, en commençant par ceux de l'erreur type en cours (`related_prerequisites`, ex. M06 → P2 calcul littéral). Un exercice de rappel (`activities.yaml`, champ `prerequisite`, 19 rappels PR01–PR19 sur P1–P4) vérifie le prérequis ; s'il est raté, des rappels `remediation` le reprennent jusqu'à deux réussites de suite, puis on revient au chapitre. Ces rappels ne portent aucune compétence du chapitre et n'ouvrent aucun diagnostic : maîtrise, fiche élève et tableau de bord n'en dépendent pas. Un prérequis porte sa classe (`level`). Il n'a pas de capsule interactive : les capsules portent sur les erreurs types du chapitre.
- **Capsules interactives** (`capsule#1`). Une capsule porte sur une erreur type du chapitre et n'est proposée que quand cette erreur a résisté à la remédiation. Les prérequis des classes précédentes n'ont que des exercices de rappel. Au plus une par jour, jamais deux fois une capsule réussie (docs/10-capsules-interactives.md, § 7).
- **Exercices « confiance »** (`confidence#1`, ratio 70/30). Les 4e, 7e et 10e exercices de chaque dizaine portent sur une compétence déjà maîtrisée (la plus avancée, difficulté moyenne), pour que l'élève ne soit pas confronté qu'à ses difficultés. Une intervention déjà commencée n'est jamais interrompue ; sans compétence maîtrisée, la progression continue normalement. Part réglable : `CONFIDENCE_SHARE`.
- Ordre : intervention commencée → tour « confiance » → remontée aux prérequis → remédiation → progression. Aucune tâche de plus pour l'enseignant : tout est automatique et justifié dans le « Pourquoi ? ».
- Plus tard, avec des traces réelles sur des milliers d'élèves : un modèle appris (BKT, puis DKT si les données le justifient) pourra remplacer le score de progression, avec la même interface et une justification pour le prof.
- `GET /api/students/{id|me}/next` ; l'écran « M'exercer » affiche « Conseillé pour toi » et « Pourquoi cet exercice ? ».
- Calculée à la demande à partir du profil recalculé : rien de nouveau n'est stocké, le rejeu du scénario de démonstration est inchangé.

**Étape 3 (rédaction sourcée) : faite.**

- Prompt `explain_with_sources` v1 : reformuler un indice validé en s'appuyant **uniquement** sur les passages du cours fournis (`[S1] § …`) ; sortie `{text, cited}`.
- Garde-fous (`app/services/rephrasing.py`, `guard`) : aucun nombre absent de l'indice ; passages cités parmi ceux fournis ; solution de l'exercice absente (`x = 5`, `x > -3`…) ; pas de copie identique. Une sortie refusée n'est jamais montrée.
- **Préparer à froid** : `python -m app.cli prepare-rephrasings --provider ollama` reformule chaque texte d'indice du pack (relance, relance après erreur, règle : 30 textes environ, donc quelques heures sur CPU, à lancer le soir). Chaque résultat est enregistré dès qu'il arrive (`prepared_rephrasing`, migration 0006) ; relancer la commande reprend où elle s'était arrêtée. Une proposition écartée par un garde-fou est gardée, avec sa raison, pour l'audit.
- **Valider** : écran « Reformulations IA » (`/referentiel/reformulations`) : l'enseignant valide, corrige ou rejette ; décisions journalisées.
- **Servir à chaud** : « Je ne comprends pas » sert d'abord la reformulation validée (instantané, mention « relu par ton professeur ») ; sinon, si un vrai modèle est configuré, appel en direct avec les mêmes garde-fous ; sinon le texte du pack.
- Si le texte du pack change, son empreinte change : l'ancienne reformulation n'est plus servie.

**Étape 4 (orchestrateur) : faite.**

- `app/agent/router.py` : question libre → intention d'une liste fermée (`pourquoi_faux`, `bloque`, `demande_solution`, `definition`, `exercice_suivant`, `verifier`, `hors_sujet`). Règles d'abord, puis similarité bge-m3 avec des phrases d'exemple, puis « bloqué » par défaut. Pas de LLM génératif.
- `app/agent/orchestrator.py` : `TutorAgent` et sa table `PLANS` (un plan fixe par intention) ; outils `hint` (SymPy + échelle + cours), `check`, `define` (notion nommée → son passage du cours), `next` (recommandation). Chaque étape est tracée (outil, résumé, durée).
- `POST /api/tutor/ask` (élève) : l'indice donné est enregistré comme un indice demandé, avec la trace de l'agent ; le texte de la question n'est **pas** conservé (données de mineurs), seule l'intention est journalisée. `POST /api/tutor/ask/preview` (enseignant) : même chose sans rien enregistrer, avec la trace complète.
- Écran « M'exercer » : champ « Pose ta question au tuteur ».
- Garde-fou commun au RAG : tout bloc du cours qui contient l'énoncé de l'exercice en cours est retiré avant affichage (le cours résout `3x + 5 = 20` en exemple).

Capture : `tuteur-question-libre.png` dans les fichiers du projet (question « c'est quoi une inconnue ? » puis « pourquoi c'est faux ? » sur E01).

**À mesurer sur ton PC** (rien de tout cela n'a pu tourner ici, faute d'Ollama) :

```bash
python -m app.cli index-resources --embed ollama      # une à deux minutes
python -m app.cli eval-retrieval --embed ollama       # compare à la mesure lexicale ci-dessus
python -m app.cli prepare-rephrasings --provider ollama --limit 2   # d'abord deux, pour mesurer la durée
```

Les seuils du routeur (`THRESHOLD` dans `router.py`) sont réglés pour le repli lexical ; pour bge-m3, la valeur 0,6 est une estimation à ajuster sur de vraies questions d'élèves.

## 8. La démo (prototype de départ)

*Le prototype ci-dessous a servi à montrer l'articulation ; les étapes 1 à 4 l'ont remplacé par le vrai code. Il reste exécutable sans base.*


```bash
pip install -r backend/requirements.txt
python tools/demo_moteur_ia.py                     # hors ligne
python tools/demo_moteur_ia.py --embed ollama      # avec bge-m3 (Ollama lancé)
python tools/demo_moteur_ia.py --embed ollama --llm ollama   # + reformulation qwen (lent)
```

Elle rejoue trois demandes d'élève sur E01 et affiche, pour chacune, la trace des étapes (routage, SymPy, indice, passages trouvés, rédaction, recommandation). Elle n'écrit rien en base. Les briques y sont simplifiées (index en mémoire au lieu de pgvector, recherche vectorielle seule, sans `referential_source`).

Extrait (mode hors ligne) :

```
=== Élève sur E01 : ['3x = 20 + 5'] — « pourquoi c'est faux ? »
    route        → pourquoi_faux (règle)
    sympy        → rupture ligne 0, erreur type M01
    indice       → niveau 1 (nudge) de l'échelle H-M01
    rag          → §2. Transformer une équation (0.30), …
    rédaction    → pack (aucun LLM)
    recommandation → E02
```

## 9. Points relevés en passant

- `split_markdown` (`packs/loader.py`) garde l'ancre explicite dans le titre : « 1. Vocabulaire {#1-vocabulaire} » donne l'ancre `1-vocabulaire-1-vocabulaire`. À corriger à l'étape 1, puisque l'ancre devient le lien « Voir le cours ».
- Le cahier des charges exclut l'« agent autonome multi-outils » (§1.2) et dit que NEORYS « n'est pas une application centrée sur un agent IA ». L'orchestrateur borné ci-dessus respecte cette règle ; si tu veux un jour un agent qui planifie lui-même, c'est une décision à ajouter dans `00-decisions.md`.
