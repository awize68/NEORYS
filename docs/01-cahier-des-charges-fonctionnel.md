# NEORYS — Cahier des charges fonctionnel détaillé du PoC

*Version 0.1 — décembre 2026 — statut : proposition à valider.*
*Sources : « NEORYS — Cahier des charges PoC v1 », « Proposition d'implémentation et PoC démonstrateur », échanges de cadrage. Les décisions prises pendant le cadrage sont rassemblées dans [00-decisions.md](00-decisions.md).*

## 1. Objet

Le PoC n'est pas une démonstration jetable. C'est **le premier noyau fonctionnel de la plateforme NEORYS**, construit pour remplir deux missions :

1. démontrer la valeur pédagogique de NEORYS auprès d'un établissement, sur le chapitre « équations et inéquations du premier degré », niveau 3e (collège) ;
2. servir de fondation technique et fonctionnelle : les objets métier, les règles et les interfaces définis ici sont ceux de la plateforme complète.

Le PoC démontre une chaîne continue : **comprendre les ressources → construire le référentiel → analyser les apprentissages → diagnostiquer → adapter l'accompagnement → observer la progression**.

### 1.1 Principe d'architecture fonctionnelle

Le cœur de NEORYS est constitué de trois éléments :

- le **référentiel pédagogique** (notions, compétences, prérequis, erreurs types, interventions, activités) ;
- le **modèle de l'élève** (preuves, états de maîtrise, diagnostics) ;
- les **traces d'apprentissage** (événements immuables).

Le tuteur intelligent, l'analyse documentaire et les tableaux de bord sont des **services** qui lisent et enrichissent ce cœur. NEORYS n'est pas une application centrée sur un agent IA.

### 1.2 Hors périmètre

Intégration Moodle ou ENT, données d'élèves réels, notation à valeur officielle, prédiction du décrochage, profilage psychologique, agent autonome multi-outils, déploiement à grande échelle.

## 2. Acteurs et rôles

| Rôle | Peut | Ne peut pas |
|---|---|---|
| Administrateur | Gérer établissements, utilisateurs, classes ; charger un pack de chapitre ; consulter les journaux | Modifier un diagnostic ou une validation pédagogique |
| Enseignant | Importer des ressources ; valider, corriger ou rejeter toute proposition ; composer les activités et évaluations ; consulter classe et élèves ; accepter, modifier ou refuser une recommandation | Supprimer une trace d'apprentissage |
| Élève (démo) | Réaliser des activités, saisir ses étapes, recevoir une intervention du tuteur | Voir les hypothèses de diagnostic brutes ou les autres élèves |
| Système (règles) | Calculer équivalences, preuves, états de maîtrise, décisions du tuteur | Valider un élément du référentiel |
| Système (IA) | Proposer des extractions, rédiger des explications, proposer une hypothèse quand aucune règle ne s'applique | Décider qu'une réponse est juste ou fausse ; valider ; choisir une intervention hors catalogue |

## 3. Règles transverses

Ces règles s'appliquent à tous les modules. Elles sont la condition pour que le PoC devienne la plateforme.

**RG-T01 — Provenance.** Tout objet du référentiel et toute conclusion pédagogique portent une provenance typée : `document` (avec passage source), `teacher` (saisie enseignant), `rule` (règle déterministe, avec identifiant et version), `ai` (modèle, version du prompt, date), `student_response` (trace d'origine), `import` (pack). La provenance est affichée dans l'interface.

**RG-T02 — Statut de validation.** Tout objet du référentiel porte un statut : `proposé` (en attente ; libellé « Proposé par l'IA » si la provenance est `ai`), `validé`, `à réviser`, `rejeté`. Un objet non validé est visuellement distingué partout où il apparaît. Un objet `rejeté` est conservé pour l'audit, jamais supprimé.

**RG-T03 — Seuls les objets validés pilotent les élèves.** Le tuteur et l'analyse des réponses n'utilisent que des compétences, erreurs types, interventions et activités au statut `validé`. Exception pour le PoC : un réglage « mode démonstration » permet d'utiliser le pack de référence avant validation, avec un bandeau visible.

**RG-T04 — Traces immuables.** Un `LearningEvent` n'est jamais modifié ni supprimé. Les preuves, états de maîtrise et diagnostics sont **recalculables** à partir des traces et des règles versionnées.

**RG-T05 — L'IA ne corrige pas.** L'exactitude mathématique d'une réponse ou d'une étape est décidée par le moteur de domaine (SymPy), jamais par le LLM.

**RG-T06 — Hypothèse et non verdict.** Un diagnostic est une hypothèse avec un niveau de confiance (faible, moyenne, haute) et des preuves justificatives. Le vocabulaire de l'interface l'exprime : « difficulté possible », « hypothèse à confirmer ». Une seule erreur ne suffit jamais à conclure à une difficulté durable.

**RG-T07 — Chapitre = pack de données.** Tout le contenu disciplinaire (compétences, notions, erreurs types, interventions, activités, politique de maîtrise) est chargé depuis un pack versionné. Le code du cœur ne contient aucune référence à un chapitre. Ajouter un chapitre = charger un pack ; ajouter une discipline dont la vérification diffère (géométrie) = ajouter un **moteur de domaine** qui implémente la même interface.

**RG-T08 — Accès LLM unique.** Tous les appels IA passent par une interface de fournisseur unique : sorties structurées validées par schéma JSON, prompts versionnés dans le dépôt, journalisation (entrée, sortie, modèle, version du prompt, durée), et jeu de tests de référence. Une sortie invalide est rejetée et signalée, jamais utilisée partiellement. Le fournisseur doit pouvoir être remplacé par un modèle local sans toucher aux services.

**RG-T09 — Journal d'audit.** Toute validation, correction, recommandation, intervention et décision du tuteur est journalisée (qui, quoi, quand, avant/après, justification).

**RG-T10 — Données.** Élèves exclusivement fictifs. Aucune copie réelle sans cadre juridique (RGPD, information des familles, accord de l'établissement). Procédure de suppression des données d'un utilisateur.

## 4. Les six modules

La profondeur de réalisation est volontairement inégale : les modules 3, 4 et 5 portent la valeur et reçoivent la profondeur ; les modules 2 et 6 restent simples dans le PoC.

| Module | Profondeur PoC |
|---|---|
| 1. Tableau de bord enseignant | Moyenne |
| 2. Analyse des ressources | **Simple** |
| 3. Référentiel pédagogique vivant | **Profonde** |
| 4. Profils des élèves | **Profonde** |
| 5. Tuteur intelligent | **Profonde** |
| 6. Évaluation et analyse | **Simple** |

---

### Module 1 — Tableau de bord enseignant

**Objectif.** Donner en une page la situation de la classe sur le chapitre et désigner les élèves et compétences qui demandent l'attention de l'enseignant.

**Écrans.** Vue classe ; accès aux fiches élèves (module 4) ; file des éléments à valider (modules 2, 3, 6) ; file des recommandations en attente (module 5).

**Fonctionnalités.**

- F1.1 Matrice élèves × compétences colorée selon les quatre états de maîtrise (non observée, fragile, en cours, maîtrisée).
- F1.2 Erreurs types les plus fréquentes dans la classe, avec le nombre d'élèves concernés et l'état des diagnostics (ouvert, confirmé, en résolution, résolu, écarté).
- F1.3 Liste « à surveiller » : élèves avec un diagnostic confirmé, un diagnostic escaladé ou une compétence fragile prérequise par d'autres.
- F1.4 Actions engagées : interventions en cours et leur résultat.
- F1.5 Compteur des éléments en attente de validation.

**Règles métier.**

- RG-M1-01 Aucun classement des élèves, aucune note globale. Les vues sont organisées par compétence.
- RG-M1-02 Une alerte est formulée comme une information (« 2 élèves : difficulté possible sur le changement de sens »), jamais comme un jugement sur l'élève.
- RG-M1-03 Chaque chiffre est cliquable jusqu'aux traces qui le justifient (traçabilité de bout en bout).
- RG-M1-04 Les états affichés sont ceux calculés par la politique de maîtrise du pack ; l'enseignant ne modifie pas un état, il peut ajouter une observation (qui devient une preuve de provenance `teacher`).

**Acceptation.** A8 (cahier v1) : le tableau de bord restitue compétences, difficultés observées et actions engagées.

---

### Module 2 — Analyse des ressources pédagogiques *(simple)*

**Objectif.** Montrer que NEORYS comprend un support ordinaire de l'enseignant sans lui imposer de format.

**Écrans.** Liste des ressources ; vue d'analyse en deux colonnes (document source à gauche, éléments extraits à droite, reliés par surlignage).

**Fonctionnalités.**

- F2.1 Import PDF et DOCX (PPTX en option). Affichage nom, type, date, état de traitement (`en attente`, `extraction`, `extrait`, `validé`, `échec`).
- F2.2 Extraction du texte et de la structure (titres, paragraphes, listes, tableaux) par du code (python-docx, PyMuPDF), sans IA.
- F2.3 Extraction pédagogique par IA : notions, définitions, méthodes, exemples, exercices, objectifs, prérequis, compétences candidates. Sortie structurée conforme à un schéma.
- F2.4 Chaque élément extrait référence le passage source (identifiant de bloc et décalage).
- F2.5 Rapprochement avec le référentiel existant : un élément extrait est soit rattaché à un objet existant (« correspond à C3 »), soit proposé comme nouvel objet.

**Règles métier.**

- RG-M2-01 Tout élément extrait par l'IA naît au statut `proposé`, provenance `ai`.
- RG-M2-02 Un élément sans passage source est marqué « non sourcé » et ne peut pas être validé sans confirmation explicite.
- RG-M2-03 L'extraction est idempotente par version de document : réimporter le même fichier ne duplique pas les propositions.
- RG-M2-04 Simplification PoC : un seul chapitre, un seul cours. La qualité de l'extraction est mesurée en la comparant au pack de référence (rappel et précision sur les notions et compétences).

**Acceptation.** A1, A2, A3.

---

### Module 3 — Référentiel pédagogique vivant *(profond)*

**Objectif.** Rendre visible et éditable la structure pédagogique du chapitre : compétences, notions, prérequis, erreurs types, interventions, activités, et leurs liens.

**Écrans.** Graphe (compétences, prérequis, notions) ; fiche compétence ; catalogue des erreurs types ; catalogue des interventions ; banque d'activités ; file de validation.

**Fonctionnalités.**

- F3.1 Graphe des compétences avec les relations `requiert` (C5 requiert C2 et C4) et les prérequis externes (P1 à P4).
- F3.2 Fiche compétence : description, critères observables, notions, prérequis, erreurs types associées, activités qui la travaillent, questions d'évaluation qui la vérifient, interventions disponibles.
- F3.3 Validation : valider, modifier (crée une nouvelle version), rejeter, marquer « à réviser ». Validation unitaire et par lot.
- F3.4 Versionnement : chaque modification crée une version ; l'historique et l'auteur sont consultables.
- F3.5 Couverture : pour chaque compétence, nombre d'activités par difficulté, nombre d'activités discriminantes, nombre de questions d'évaluation. Signalement des trous (« C1 : aucune activité discriminante »).
- F3.6 Génération d'activités assistée par IA (simple dans le PoC) : le LLM propose une variante d'activité ; le moteur de domaine vérifie la solution et le corrigé ligne à ligne ; l'activité naît `proposée`.
- F3.7 Import et export d'un pack (YAML) : c'est le mécanisme d'extensibilité.

**Règles métier.**

- RG-M3-01 Une compétence possède un code unique dans le pack, au moins un critère observable et au moins une notion.
- RG-M3-02 Le graphe `requiert` est acyclique ; le système refuse une relation qui crée un cycle.
- RG-M3-03 Une erreur type référence au moins une compétence et au moins un détecteur déterministe. Une erreur type sans détecteur ne peut être reconnue que par l'IA ; elle reste alors au statut `proposé` et ses détections sont de confiance faible.
- RG-M3-04 Une intervention référence au moins une erreur type ciblée et au moins une activité de vérification.
- RG-M3-05 Une activité mathématique n'est validable que si le moteur de domaine a vérifié l'énoncé, la solution attendue et chaque ligne du corrigé.
- RG-M3-06 Modifier un objet validé ne modifie pas l'historique : les traces déjà analysées gardent la référence de la version utilisée.
- RG-M3-07 Rejeter une compétence utilisée par des activités validées exige de réaffecter ou de rejeter ces activités.

**Acceptation.** A2, A3, A9 ; critère « Référentiel : liens explicites entre compétences et activités ».

---

### Module 4 — Profils des élèves *(profond)*

**Objectif.** Pour chaque élève, montrer ce qui est observé, ce qui est estimé et ce qui est supposé, en distinguant clairement les trois.

**Écrans.** Fiche élève : profil de compétences, chronologie des traces, diagnostics, interventions. Vue détaillée d'une trace (étapes de l'élève, ligne où l'équivalence se casse, erreur type reconnue).

**Fonctionnalités.**

- F4.1 Profil de compétences : état de maîtrise par compétence, nombre de preuves, preuves les plus récentes, évolution par séance.
- F4.2 Chronologie : toutes les traces, avec le résultat de l'analyse déterministe.
- F4.3 Vue d'une trace : les étapes de l'élève, chaque ligne marquée « équivalente » ou « rupture », l'erreur type reconnue et le détecteur qui l'a reconnue.
- F4.4 Diagnostics : hypothèse, confiance, preuves pour et contre, statut, interventions essayées et résultat.
- F4.5 « Pourquoi cet état ? » : explication générée à partir des règles (et non par le LLM), par exemple « Maîtrisée : 4 preuves positives (poids 10), dont 1 question discriminante ; aucune erreur dans les 3 dernières preuves ».

**Règles métier — preuves (Evidence).**

- RG-M4-01 Chaque trace analysée produit zéro, une ou plusieurs preuves. Une preuve relie une trace à une compétence, avec une polarité (+/−), un poids et une nature.
- RG-M4-02 Poids (pack `mastery_policy.yaml`, version 1) : réponse finale seule correcte 1 ; étapes correctes 2 ; activité discriminante réussie 3 ; vérification réussie après intervention 3 ; erreur type reconnue −3 ; erreur non classée −1 ; réponse finale seule fausse −1. Les compétences secondaires d'une activité reçoivent la moitié du poids.
- RG-M4-03 Une erreur type reconnue produit une preuve négative **sur les compétences de l'erreur type**, pas sur toutes les compétences de l'activité. Les autres compétences de l'activité ne reçoivent rien (« non concluant »).
- RG-M4-04 Une erreur de notation ou de contexte (représentation sur la droite graduée, conclusion) n'annule pas la preuve positive de résolution : la résolution et la présentation sont évaluées séparément.

**Règles métier — états de maîtrise** (évalués dans l'ordre, le premier qui s'applique l'emporte) :

| État | Règle |
|---|---|
| Non observée | Aucune preuve. |
| Fragile | La preuve la plus récente est négative, **ou** la compétence est visée par un diagnostic ouvert ou confirmé. |
| Maîtrisée | Somme des poids positifs sur les 6 dernières preuves ≥ 6, **et** au moins une preuve discriminante ou de vérification positive, **et** aucune preuve négative parmi les 3 dernières, **et** aucun diagnostic « en résolution » sur la compétence. |
| En cours | Tous les autres cas. |

- RG-M4-05 Conséquence voulue : une bonne réponse finale seule (poids 1) ne suffit jamais à déclarer une compétence maîtrisée ; il faut observer le raisonnement ou réussir une question discriminante.
- RG-M4-06 Conséquence voulue : une compétence n'est pas déclarée maîtrisée le jour même d'une remédiation ; il faut une réussite lors d'une séance ultérieure (révision espacée).
- RG-M4-07 L'état est toujours recalculé, jamais saisi. Changer la politique de maîtrise (nouvelle version) permet de recalculer tous les profils.

**Acceptation.** A5, A7 ; critère « Suivi : mise à jour du profil après une nouvelle activité ».

---

### Module 5 — Tuteur intelligent *(profond)*

**Objectif.** Boucle d'accompagnement contrôlée : observer → diagnostiquer → choisir une action dans un catalogue autorisé → observer à nouveau → réviser.

**Écrans.** Espace élève (activité, saisie des étapes ligne par ligne, retour du tuteur) ; panneau enseignant « décision du tuteur » (hypothèse, raison du choix, résultat de la vérification).

**Fonctionnalités.**

- F5.1 Analyse déterministe étape par étape de chaque réponse (voir §5).
- F5.2 Gestion du cycle de vie des diagnostics.
- F5.3 Sélection déterministe de l'action suivante (politique du tuteur).
- F5.4 Déroulé d'une intervention : explication (reformulée par le LLM pour l'élève, à partir du texte du catalogue), activités de remédiation, activités de vérification.
- F5.5 Justification affichée à l'enseignant : « M02 confirmée (2 occurrences : LE-B-04, LE-B-07) → intervention I02, priorité 1, jamais essayée ».
- F5.6 Mode « validation enseignant » (option) : une recommandation attend l'accord de l'enseignant avant d'être présentée à l'élève.

**Règles métier — diagnostics.**

| Statut | Entrée dans le statut |
|---|---|
| Ouvert | Première détection d'une erreur type. Confiance faible si reconnue seulement par la réponse finale, moyenne si reconnue à une étape ou par un contrôle de notation ou de contexte. |
| Confirmé | Deuxième occurrence de la même erreur type (confiance haute). |
| Écarté | Activité discriminante ou de vérification réussie alors que le diagnostic est ouvert et qu'aucune intervention n'a eu lieu. La réussite d'un exercice d'entraînement ne suffit pas. |
| En résolution | Toutes les activités de vérification d'une intervention réussies. |
| Résolu | Activité discriminante réussie lors d'une séance ultérieure. |
| Escaladé | Deux interventions en échec : signalé à l'enseignant, plus d'action automatique. |

- RG-M5-01 Rechute : une nouvelle détection sur un diagnostic en résolution ou résolu le repasse à « confirmé ». Une nouvelle détection après « écarté » ouvre un nouveau diagnostic.

**Règles métier — politique du tuteur** (pack `mastery_policy.yaml`).

- RG-M5-02 Confiance faible ou moyenne → d'abord **vérifier l'hypothèse** : proposer une activité qui discrimine l'erreur type, non encore faite (ordre : discriminante, entraînement, puis vérification). Si l'activité proposée est un exercice d'entraînement et qu'il est réussi, l'hypothèse reste ouverte et le tuteur propose ensuite une activité de vérification : une bonne réponse ne prouve pas la maîtrise.
- RG-M5-03 Confiance haute → appliquer l'intervention de plus haute priorité du catalogue, non encore essayée, pour cette erreur type.
- RG-M5-04 Après une intervention → proposer ses activités de vérification. Succès : « en résolution ». Échec : intervention suivante.
- RG-M5-05 Deux échecs → « escaladé » ; recommandation adressée à l'enseignant.
- RG-M5-06 Plusieurs diagnostics actifs → traiter d'abord celui dont la compétence est la plus en amont dans le graphe `requiert`, puis la confiance la plus haute.
- RG-M5-07 Le tuteur ne choisit jamais hors du catalogue validé. Le LLM peut reformuler une explication, jamais choisir l'action.
- RG-M5-08 Si aucun détecteur ne reconnaît une erreur (rupture d'équivalence non classée), le LLM peut proposer une hypothèse **parmi les erreurs types du catalogue** ou « autre » ; elle naît avec une confiance faible et provenance `ai`. Une hypothèse « autre » est transmise à l'enseignant et peut devenir une nouvelle erreur type du pack après validation.

**Acceptation.** A5, A6, A7 ; critères « Analyse des erreurs » et « Adaptation ».

---

### Module 6 — Évaluation et analyse pédagogique *(simple)*

**Objectif.** Importer un contrôle conçu librement par l'enseignant, relier ses questions aux compétences et produire une synthèse par compétence.

**Écrans.** Import du sujet ; table questions × compétences (proposée puis validée) ; matrice de couverture ; saisie ou import des réponses ; synthèse.

**Fonctionnalités.**

- F6.1 Import DOCX ou PDF du sujet ; découpage en questions (code + IA), barème détecté.
- F6.2 Proposition par l'IA des compétences mobilisées par chaque question, avec rôle (principale / secondaire) et justification ; validation enseignante.
- F6.3 Matrice de couverture : compétences évaluées, compétences absentes, poids de chaque compétence dans le barème.
- F6.4 Saisie des réponses (étapes) : chaque réponse devient une trace analysée comme au module 5.
- F6.5 Synthèse : réussite par compétence et par question, erreurs types observées, évolution par rapport aux séances précédentes.

**Règles métier.**

- RG-M6-01 La présence d'un mot-clé dans une question ne suffit pas à associer une compétence : l'IA doit justifier par l'étape attendue ; l'association reste `proposée` jusqu'à validation.
- RG-M6-02 Une question est rattachée à au moins une compétence principale avant que ses réponses soient analysées.
- RG-M6-03 La note proposée (barème) n'a aucune valeur officielle ; l'enseignant reste seul responsable de la note.
- RG-M6-04 Simplification PoC : un seul contrôle, saisie des réponses par l'enseignant ou par le scénario rejoué.

**Acceptation.** A4.

## 5. Le moteur de diagnostic déterministe

C'est le composant qui rend le diagnostic crédible face à un établissement. Il est entièrement testable sans IA.

**Entrée.** L'énoncé (relation en syntaxe SymPy), les lignes de l'élève, éventuellement sa réponse finale, sa représentation sur la droite graduée (borne, borne incluse ou non, côté) et sa conclusion.

**Algorithme.**

1. **Équivalence ligne à ligne.** Pour chaque ligne, calculer l'ensemble des solutions réelles (SymPy `solveset`). La ligne *i* est équivalente si son ensemble est égal à celui de la ligne *i − 1*. Le résultat est la première ligne de rupture, ou aucune.
2. **Reconnaissance de la rupture.** Sur la ligne de rupture, appliquer à la ligne précédente chaque **transformation fautive** du catalogue (par exemple `move_term_keep_sign` : transposer un terme sans changer son signe ; `divide_negative_keep_direction` : diviser par un négatif sans changer le sens). Si une transformation fautive produit le même ensemble de solutions que la ligne de l'élève, l'erreur type est reconnue (détecteur `step_mutation`).
3. **Réponse finale seule.** Si l'élève ne donne que la réponse, appliquer les transformations fautives à l'énoncé et comparer (détecteur `answer_signature`, confiance plus faible).
4. **Représentation.** Comparer la droite graduée saisie à l'ensemble trouvé par l'élève lui-même : même borne et même côté, mais borne incluse au lieu d'exclue (ou l'inverse), correspond à l'erreur M05.
5. **Contexte.** Pour un problème, comparer la conclusion à la réponse entière attendue (M07).
6. **Aucune correspondance.** Erreur non classée : preuve négative faible et appel optionnel au LLM (RG-M5-08).

Exemple, élève A : `3x + 5 = 20` → `3x = 20 + 5`. Ensemble {5} puis {25/3} : rupture en ligne 1. La transformation fautive `move_term_keep_sign` appliquée à `3x + 5 = 20` donne `3x = 20 + 5`, d'ensemble {25/3} : erreur type M01 reconnue.

Un prototype de ce moteur est fourni dans `tools/validate_pack.py`. Il rejoue l'intégralité du scénario et vérifie les résultats attendus.

## 6. Ordre de réalisation recommandé

1. **Tranche verticale d'abord (semaines 1 à 4).** Pack saisi à la main ; moteur de domaine ; preuves et maîtrise ; tuteur ; fiche élève ; espace élève minimal. Les scénarios A, B et C tournent de bout en bout avant toute extraction IA.
2. **Référentiel et tableau de bord (semaines 4 à 6).** Module 3 complet, module 1.
3. **IA documentaire (semaines 6 à 8).** Module 2 puis module 6 ; l'extraction est mesurée contre le pack de référence.
4. **Stabilisation (semaines 8 à 10).** Rejeu du scénario, tests de référence LLM, préparation de la présentation.

La maquette est construite directement dans l'application React avec les données de `data/demo/expected_states.yaml`, et non dans un outil de maquettage séparé : elle devient la phase 1 de l'application unique.

## 7. Exigences non fonctionnelles

| Critère | Exigence |
|---|---|
| Reproductibilité | Le scénario de démonstration est rejoué à l'identique à partir des traces (commande unique de réinitialisation). Le LLM est désactivable : la démonstration fonctionne avec des explications pré-rédigées. |
| Explicabilité | Tout état, diagnostic ou décision affiche les règles et les preuves qui l'ont produit. |
| Robustesse | Import en échec, sortie IA invalide ou saisie illisible : message clair, aucune donnée partielle enregistrée. |
| Performance | Analyse d'une réponse en moins d'une seconde (moteur déterministe) ; traitements IA asynchrones avec état visible. |
| Testabilité | Le moteur de domaine, les preuves, la maîtrise et la politique du tuteur sont couverts par des tests unitaires alimentés par le pack et `expected_states.yaml`. |
| Environnement | Windows 11 + WSL2 (Ubuntu) + Docker Desktop ; services lancés par Docker Compose. |

## 8. Correspondance avec le cahier des charges v1

| Exigence v1 | Couverte par |
|---|---|
| F01 Gestion des ressources | F2.1 |
| F02 Analyse documentaire | F2.2, F2.3 |
| F03 Structuration pédagogique | F2.4, F2.5, F3.1, F3.2 |
| F04 Validation enseignante | RG-T02, F3.3, F6.2 |
| F05 Préparation des activités | F3.6, RG-M3-05 |
| F06 Analyse des évaluations | Module 6 |
| F07 Analyse des réponses | §5, F4.3 |
| F08 Accompagnement adaptatif | Module 5 |
| F09 Tableau de bord | Module 1, module 4 |
| F10 Traçabilité | RG-T01, RG-T04, RG-T09 |
| A1 à A10 | Indiqués module par module ; A10 couvert par §7 (reproductibilité) |
