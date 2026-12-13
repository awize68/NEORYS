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

| Mode | Usage |
|---|---|
| `NEORYS_LLM_PROVIDER=offline` (défaut) | Rejoue l'enregistrement correspondant au document (`data/llm_recordings/<prompt>-v<version>-<empreinte>.json`). Démonstration sans clé, CI, tests. Un document sans enregistrement échoue avec un message qui l'explique. |
| `NEORYS_LLM_PROVIDER=anthropic` | API Claude : `claude-opus-5-5`, réflexion adaptative, effort `high`, sortie structurée, repli serveur si refus. Clé dans `ANTHROPIC_API_KEY`. |

L'extraction s'exécute en tâche de fond ; l'écran se met à jour pendant l'état « extraction ». Remplacer Claude par un modèle local revient à écrire une classe `LlmProvider` de plus.

## 4. Évaluation (RG-M2-04)

```bash
python -m app.cli eval-extraction                                          # enregistrement rejoué
ANTHROPIC_API_KEY=... python -m app.cli eval-extraction --provider anthropic --record   # vrai modèle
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

> **Limite à connaître.** Cet enregistrement de référence a été **rédigé à la main** pendant le développement : il valide la chaîne (citations, rapprochements, fusion, métriques), pas la qualité du modèle. Le score de Claude s'obtient avec `--provider anthropic --record`, qui remplace l'enregistrement par la vraie réponse. À noter aussi : C4 (« nombres relatifs et opérations inverses ») n'est pas un objectif annoncé par le cours ; un extracteur ne la retrouve qu'à partir des points de vigilance sur le signe. C'est le premier point à observer sur la sortie réelle.

La précision mesurée ici ne pénalise pas un mauvais rattachement vers un autre objet du pack (par exemple un objectif rattaché à C3 au lieu de C5) : il faudrait une vérité terrain élément par élément. Le format `--truth` est prévu pour recevoir celle du corpus de cours en préparation (`data/corpus/`).

## 5. Ce qui reste hors de ce module

- Transformer un exercice validé en activité vérifiée par le moteur SymPy (F05).
- Import PPTX (option F2.1).
- Plongements (`ResourceChunk.embedding`) et recherche sémantique : la colonne existe, rien ne la remplit encore.
- Extraction des évaluations (module 6) : le contrôle de démonstration n'a pas d'enregistrement, son analyse hors ligne échoue avec un message explicite.
