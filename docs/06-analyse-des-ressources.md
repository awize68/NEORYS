# NEORYS — Module 2 : analyse des ressources pédagogiques

*Étapes 3 et 4 du PoC. Exigences F01 à F04 du cahier des charges v1 (F2.1 à F2.5, RG-M2-01 à RG-M2-04 de [docs/01](01-cahier-des-charges-fonctionnel.md)).*

## 1. Ce que fait le module

L'enseignant importe un support ordinaire (PDF, Word, Markdown). NEORYS le lit, propose les éléments pédagogiques qu'il y repère, et l'enseignant décide de chacun d'eux. Seuls les éléments validés entrent dans le référentiel.

```
import (F2.1) ──► lecture en blocs, sans IA (F2.2) ──► extraction par l'IA, sortie validée par schéma (F2.3)
      │                                                        │
      ▼                                                        ▼
versions, empreinte,                         citation vérifiée par le code (F2.4)
pas de doublon (RG-M2-03)                    rapprochement contrôlé avec le référentiel (F2.5)
                                                               │
                                                               ▼
                                     zone de proposition (extracted_item) : « Proposé par l'IA »
                                                               │  valider · modifier · rejeter · plus tard
                                                               ▼
                               référentiel : objet existant + lien source, ou nouvel objet « validé »
                               (provenance ai + passage + modèle + version du prompt + appel journalisé)
```

## 2. Les étapes

**Import et versionnement.** Le fichier est stocké hors du dépôt (`NEORYS_STORAGE_DIR`) sous son empreinte SHA-256. Le même fichier réimporté dans le même cours renvoie la ressource existante. Un fichier de même nom mais de contenu différent devient la version suivante (même `lineage_id`). États : `en attente` → `extraction` → `extrait` (propositions à valider) → `validé` (plus rien en attente), ou `échec` avec le motif.

**Lecture sans IA.** python-docx (titres, paragraphes, listes, tableaux, dans l'ordre du document) et PyMuPDF (blocs de texte, titres détectés par la taille ou la graisse, puces). Chaque bloc reçoit un identifiant `b001`, `b002`… et un `locator` (paragraphe ou page). Les éléments de liste d'une section « Exercices » deviennent un bloc par exercice. Un document sans texte (scan) échoue avec un message clair.

**Extraction par l'IA.** Prompt `extract_course_structure` v2 ([backend/app/llm/prompts.py](../backend/app/llm/prompts.py)). Le modèle reçoit les blocs numérotés et le catalogue du référentiel (codes et intitulés). Il renvoie, pour chaque élément : type (`concept`, `definition`, `competency`, `objective`, `prerequisite`, `misconception`, `method`, `example`, `exercise`), intitulé, contenu, bloc source, **citation exacte**, code d'un objet existant s'il désigne la même chose, et une justification. La sortie est contrainte par un schéma JSON et revalidée par Pydantic ; une sortie invalide, un refus ou une réponse tronquée font échouer l'extraction en bloc (rien n'est utilisé partiellement).

**Contrôles par le code (D17).**
- La citation est recherchée dans le bloc annoncé, puis dans tout le document, avec une tolérance typographique (apostrophes, tirets, espaces, casse). Trouvée : décalages enregistrés, passage surligné à l'écran. Introuvable : l'élément est « non sourcé » et ne peut être validé qu'avec une confirmation explicite (RG-M2-02).
- Le code proposé n'est retenu que s'il existe et désigne le bon type d'objet (un objectif ne peut pas être rattaché à une notion). Sinon, un rapprochement lexical est tenté (seuil 0,6) ; sinon l'élément est proposé comme nouvel objet.

**Décision de l'enseignant.** Écran en deux colonnes : le document à gauche (bloc et citation surlignés), les propositions à droite, groupées par type. Une proposition de l'IA a un cadre pointillé violet et l'étiquette « Proposé par l'IA » ; un élément validé a un cadre vert et l'étiquette « Enseignant · Validé ». Actions : **Valider**, **Modifier** (type, intitulé, contenu, et cible : rattacher à un autre objet ou créer un nouvel objet), **Rejeter**, **Plus tard** (`à réviser`). Chaque décision crée une `Validation` (avant / après) et une entrée du journal d'audit ; la proposition brute est conservée si l'enseignant l'a modifiée.

**File « À valider » et validation en lot.** Toutes les propositions du cours (extractions de tous les documents, reformulations d'indices préparées la nuit) arrivent dans une file unique, `À valider` dans le menu, avec leur nombre. Elles y sont partagées en deux :
- *prêt à valider en lot* : proposition sourcée (citation retrouvée) qui se rattache à un objet existant du référentiel du bon type, ou annotation de la ressource (méthode, exemple, exercice) ; reformulation passée par le garde-fou et dont l'indice d'origine n'a pas changé. Tout est coché ; l'enseignant relit, décoche ou rejette ce qu'il écarte, puis valide d'un geste ;
- *à revoir un par un* : nouvel objet du référentiel, élément non sourcé, élément mis de côté (« plus tard »), reformulation dont l'indice a changé. Le lien ouvre l'écran en deux colonnes ci-dessus.

`POST /api/courses/{cours}/review-queue/validate` revérifie chaque élément et refuse le lot entier (409) si l'un d'eux doit être revu un par un. Chaque élément passe par la même fonction que la validation unitaire : même fusion, même `Validation` (commentaire « validation en lot depuis la file « À valider » »), même journal, plus une entrée `review_queue.validate_batch` qui liste le lot. Sur la démo : 49 propositions sur 51 se valident en lot, les 2 nouveaux objets (« Image de la balance », l'objectif de C7) restent à revoir ; préparer le chapitre passe de 58 clics à 5 (`tests/test_review_queue.py`).

**Fusion dans le référentiel.**
| Type extrait | Effet de la validation |
|---|---|
| notion, définition | rattachement à une notion `Kxx`, ou nouvelle notion |
| compétence, objectif | rattachement à une compétence `Cx`, ou nouvelle compétence |
| prérequis | rattachement à `Px`, ou nouveau prérequis |
| erreur type | rattachement à `Mxx`, ou nouvelle erreur type (sans détecteur : elle n'est pas encore reconnue automatiquement) |
| méthode, exemple, exercice | validé et rattaché à la ressource (D19) |

Un nouvel objet est créé au statut `validé`, provenance `ai`, `provenance_ref = RES-…#bloc`, avec le modèle, la version du prompt et l'appel `llm_call` dans `provenance_detail`. Dans tous les cas, un lien `ReferentialSource` relie l'objet au passage : la page Référentiel (module 3) peut montrer, pour chaque compétence, les ressources qui la traitent.

**Garantie RG-T03 (D16).** Les propositions sont dans `extracted_item`, une table que ni le tuteur ni l'analyse des réponses ne lisent. Tant que l'enseignant n'a rien validé, le référentiel est strictement inchangé (vérifié par `test_import_extract_validate_and_merge`).

## 3. Fournisseur LLM

| `LLM_PROVIDER` | Usage |
|---|---|
| `replay` / `offline` (défaut) | Rejoue l'enregistrement correspondant au document (`data/llm_recordings/<prompt>-v<version>-<empreinte>.json`). Démonstration sans clé, CI, tests. Un document sans enregistrement échoue avec un message qui l'explique. |
| `ollama` | Modèle local servi par Ollama, `qwen3.5:9b` par défaut, `qwen3:4b` en repli sur une machine modeste. Réflexion désactivée, contexte 8192, appel par `/api/generate`. |
| `openai_compat` | Toute API compatible OpenAI (URL, clé, modèle configurables) : offre gratuite si le local est trop lent. |
| `anthropic` | API Claude : `claude-opus-5-5`, réflexion adaptative, effort `high`, sortie structurée, repli serveur si refus. Clé dans `ANTHROPIC_API_KEY`. |

**Deux stratégies d'extraction.** Un grand modèle reçoit le document entier en un appel (`extract_course_structure` v2). Un petit modèle local s'y perd : il reçoit l'extraction **découpée** (`EXTRACTION_STRATEGY=auto` choisit seule). Le document est coupé en le moins de morceaux possible (8 000 caractères au plus, soit un seul pour tous les documents du corpus), de préférence avant un titre ; chaque morceau est interrogé quatre fois, une par groupe de types (référentiel : objectifs, compétences, prérequis ; notions : définitions, notions ; erreurs types ; activités : méthodes, exemples, exercices), avec un schéma restreint à ces types. Le prompt place la consigne, le référentiel et le document AVANT la courte demande propre au groupe : les quatre appels d'un morceau commencent par le même texte, qu'Ollama ne recalcule pas. Les résultats sont fusionnés puis dédoublonnés (même type, même intitulé). La suite est identique : citation vérifiée par le code, rapprochement contrôlé, validation enseignante.

**Premier essai réel et corrections.** Sur le cours de démonstration, `qwen3.5:9b` sur CPU (prompt découpé v2, 6 appels, 2 146 s) a donné : compétences rappel 83 %, précision 69 % (28 proposées pour 6 attendues : titres, énoncés d'exercices, propriétés), notions 85 % / 93 %, prérequis 100 %, erreurs types 12 %, C4 manquante. Corrections (prompt découpé v4) :
- définition explicite d'une compétence (verbe à l'infinitif, sans nombre ni équation) avec contre-exemples ;
- un appel dédié aux erreurs types, qui cherche les « point de vigilance », « attention », « remarque », « pourquoi ? » et les règles qui changent un résultat, et formule l'erreur elle-même ;
- la compétence implicite d'un point de vigilance (signes, opération inverse, soit C4) est demandée explicitement ;
- un **post-traitement déterministe** des propositions d'un petit modèle : un titre de section est écarté, un énoncé chiffré ou tiré d'un exercice devient un exercice (ou un exemple), un intitulé sans verbe à l'infinitif devient une notion, et une seule compétence est gardée par code du référentiel. Les intitulés de l'essai réel forment un jeu de non-régression (`test_small_model_competencies_are_sorted_deterministically`).

**Deuxième essai réel.** Avec le prompt v4 et un plafond de 1 536 jetons par appel, `qwen3.5:9b` n'a rendu que 12 éléments (notions et erreurs types : précision 100 %, rappel 69 % et 38 %), et aucune compétence, aucun prérequis, aucun exercice. Cause : les deux appels aux réponses les plus longues (référentiel ; méthodes, exemples et exercices) atteignaient le plafond, la réponse coupée n'était plus du JSON valide et l'appel entier était rejeté, sans que l'évaluation le dise. Corrections : plafond porté à 3 072 jetons (le contexte de 8 192 le permet), éléments complets d'une réponse coupée récupérés et revalidés un par un, appels sautés ou coupés affichés en fin d'évaluation, jetons des appels rejetés comptés, délai d'un appel porté à 1 800 s.

**Troisième essai réel.** Après cette correction : 58 éléments, compétences et prérequis à 100 % de rappel, mais des erreurs types rangées en compétences (« Transposer un terme sans changement de signe ») ou en notions (« Erreur de signe lors de la division… »), d'où une précision de 73 % (compétences) et 71 % (notions), et un rappel de 50 % sur les erreurs types. Corrections (prompt découpé v5) : tout intitulé qui décrit une erreur (« erreur », « oubli », « sans changer », « au lieu de », « à éviter », « inversion », « mal », « non interprétée »…) devient une erreur type, quel que soit l'appel qui l'a produit, sa précision entre parenthèses est retirée, et une seule erreur type est gardée par code du référentiel ; la consigne des notions cite le vocabulaire, les types d'objets et les procédés (K03, K04, K08, K13 manquaient). Sur les intitulés de l'essai, les six erreurs mal rangées retrouvent leur code (M01, M02, M03, M04, M07, M08).

**Sorties invalides.** Ollama reçoit le schéma JSON dans `format` (génération contrainte) ; l'API compatible OpenAI le reçoit dans `response_format`, avec repli sur le mode JSON simple. Une réponse qui reste invalide est renvoyée au modèle avec la liste des erreurs de validation, deux fois au plus. Si elle l'est encore, l'appel est journalisé en échec ; en mode découpé, seul ce morceau est sauté, et l'extraction se termine avec un avertissement visible (« 1 appel sur 6 sans sortie valide »). Rien d'invalide n'entre dans la zone de proposition.

**Durée et coût.** Sur CPU, un appel prend de l'ordre d'une à trois minutes ; le cours de démonstration en demande 4. Les réponses sont mises en cache par empreinte (modèle, prompt, texte du morceau) : réanalyser ou réimporter un document identique ne rappelle pas le modèle. Mesure sur un serveur Ollama simulé (jetons estimés à 3,5 caractères par jeton, réutilisation du préfixe de la requête précédente comme le fait Ollama) : corpus complet, 36 appels et environ 25 200 jetons à calculer avant, 40 appels et 15 800 jetons après (moins 37 %, malgré l'appel ajouté pour les erreurs types) ; cours de démonstration, 6 appels et 4 600 jetons avant, 4 appels et 3 100 jetons après (moins 33 %) ; deuxième passage, 0 appel. La longueur des réponses ne se mesure qu'avec le vrai modèle ; elle est plafonnée (3 072 jetons par appel ; une réponse coupée garde ses éléments complets) et la consigne demande des réponses courtes (une phrase, 3 à 8 mots cités, rien pour un exercice). L'extraction s'exécute en tâche de fond, l'état est enregistré après chaque appel (`extraction_run.steps_done / steps_total`) et l'écran affiche une barre de progression.

## 4. Évaluation (RG-M2-04)

```bash
python -m app.cli eval-extraction                                          # enregistrement rejoué
python -m app.cli eval-extraction --provider ollama                # Qwen local
python -m app.cli eval-corpus --provider ollama                    # corpus complet, 40 appels
ANTHROPIC_API_KEY=... python -m app.cli eval-extraction --provider anthropic --record   # API Claude
python -m app.cli eval-extraction cours.pdf --truth verite.yaml --json rapport.json     # autre document
```

Mesures, par type d'objet : **rappel** (objets attendus retrouvés), **rappel lexical seul** (sans le code proposé par l'IA, pour isoler ce qu'apporte le modèle), **précision** (part des propositions rattachées à un objet attendu), liste des éléments nouveaux à examiner, et taux de citations retrouvées.

Résultat sur `data/demo/documents/cours-equations.docx`, avec l'enregistrement de référence :

| Objet | Rappel | Lexical seul | Précision | Manquants / nouveaux |
|---|---|---|---|---|
| Compétences (C1 à C6) | 100 % | 83 % | 86 % | nouveau : « Utiliser une équation ou une inéquation pour résoudre un problème » |
| Notions (K01 à K13) | 100 % | 100 % | 93 % | nouveau : « Image de la balance » |
| Prérequis (P1 à P4) | 100 % | 100 % | 100 % | — |
| Erreurs types (M01 à M08) | 25 % | 12 % | 100 % | le cours ne signale que M01 et M04 |

51 éléments, 51 citations retrouvées.

> **Limite à connaître.** Cet enregistrement de référence a été **rédigé à la main** pendant le développement : il valide la chaîne (citations, rapprochements, fusion, métriques), pas la qualité du modèle. Le score d'un vrai modèle s'obtient avec `--provider ollama` (ou `openai_compat`, `anthropic`) ; `--record` enregistre ses réponses pour les rejouer. À noter aussi : C4 (« nombres relatifs et opérations inverses ») n'est pas un objectif annoncé par le cours ; un extracteur ne la retrouve qu'à partir des points de vigilance sur le signe. C'est le premier point à observer sur la sortie réelle.

La précision mesurée ici ne pénalise pas un mauvais rattachement vers un autre objet du pack (par exemple un objectif rattaché à C3 au lieu de C5) : il faudrait une vérité terrain élément par élément. C'est ce que fait l'évaluation sur le corpus.

### Évaluation sur le corpus (`data/corpus/`)

`python -m app.cli eval-corpus` mesure deux étages sur les 11 fichiers du corpus (équations et fonctions linéaires, DOCX, PDF, PPTX). **Lecture, sans IA : conforme sur 11 documents sur 11** ; tous les passages attendus par la vérité terrain sont retrouvés dans les blocs (équations Word rendues « x = 12/4 », tableaux PDF, notes du présentateur des diaporamas), et l'interrogation scannée échoue proprement. **Extraction** : rappel et précision par type d'objet, codes facultatifs, provenance, nouveaux objets attendus et pièges (grille « socle », fiche méthode prise pour une notion…). Elle n'est mesurée qu'avec un vrai modèle (`--provider ollama`), aucune sortie de modèle n'étant enregistrée dans le dépôt.

## 5. Ce qui reste hors de ce module

- Transformer un exercice validé en activité vérifiée par le moteur SymPy (F05).
- Plongements (`ResourceChunk.embedding`) et recherche sémantique : la colonne existe, rien ne la remplit encore.
- Extraction des évaluations (module 6) : le contrôle de démonstration n'a pas d'enregistrement, son analyse hors ligne échoue avec un message explicite.
