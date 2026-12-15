# Capsules interactives, toutes matières

*Décembre 2026. Branchées dans l'application : préparation par l'IA, relecture dans « À valider », proposition par le recommandeur dans les cas opportuns, écran élève et retour du résultat (§ 7).*

Une capsule est un parcours de 8 minutes sur **un besoin précis** d'un élève (une erreur type repérée par le moteur). Elle part de la capsule « Priorités opératoires » proposée par Hafid et la généralise : **un seul lecteur**, **une brique de données par capsule**, et **un petit catalogue de gestes** réutilisés d'une matière à l'autre.

| Élément | Emplacement |
|---|---|
| Lecteur générique (une page HTML autonome, aussi utilisée par l'application) | [frontend/public/capsules/lecteur.html](../frontend/public/capsules/lecteur.html) |
| Démonstration avec 5 capsules (à ouvrir dans un navigateur) | [capsules/demo.html](../capsules/demo.html) |
| Briques d'exemple : maths, français, histoire, SVT, anglais | [data/capsules/](../data/capsules/) |
| Vérification des briques et construction de la démo | [tools/build_capsules.py](../tools/build_capsules.py) |
| Vérification dans l'application (structure, calculs par SymPy) | [backend/app/core/capsules.py](../backend/app/core/capsules.py) |
| Préparation par l'IA, relecture, résultats | [backend/app/services/capsules.py](../backend/app/services/capsules.py) |

```bash
python tools/build_capsules.py           # vérifie toutes les briques
python tools/build_capsules.py --write   # vérifie puis régénère capsules/demo.html
```

## 1. Un squelette commun en six étapes

Le squelette ne change pas d'une matière à l'autre. À chaque étape, l'élève **fait** quelque chose : il ne fait jamais que lire.

| Étape | Ce que fait l'élève | Pourquoi il se sent impliqué |
|---|---|---|
| Avant de commencer | Il choisit son **défi** : combien de bonnes réponses il vise au quiz. | Il se fixe un but à lui ; le bilan dit s'il l'a atteint. |
| 1. Situation | Deux camarades ne sont pas d'accord : il choisit **qui a raison**. | Il prend position avant de savoir. Le piège proposé est exactement son erreur type. |
| 2. Méthode | Trois règles et trois réflexes, puis « C'est noté ». | Court, avec un exemple sous chaque règle. |
| 3. Démonstration | Le tableau avance étape par étape, et à certains moments **il prévoit la suite** avant de la voir. | Il anticipe au lieu de regarder. |
| 4. À toi | Une ou deux activités prises dans le catalogue de gestes (§ 2). Chaque erreur est expliquée sur-le-champ, et il peut réessayer. | Il manipule ; se tromper ne coûte rien. |
| 5. Quiz | Pour chaque question : sa réponse, puis **« Je le sais » ou « J'hésite »**. | Il réfléchit à ce qu'il sait vraiment. Une erreur faite avec certitude est signalée comme la plus importante à retenir. |
| 6. Bilan | Verdict (acquis, presque acquis, à reprendre), défi relevé ou non, **comment il se sent**, et une phrase facultative « dis-le avec tes mots ». | Il est écouté ; « Je n'y arrive pas » déclenche la porte de sortie du tuteur. |

Le texte s'adresse à l'élève sans marque de genre (« Je le sais », « Je n'y arrive pas ») et peut afficher son prénom si la brique le fournit.

## 2. Catalogue de gestes

Le squelette est commun ; les interactions, elles, dépendent de la matière. Plutôt qu'un geste par matière, cinq gestes simples couvrent la plupart des besoins. Chacun fonctionne au doigt sur téléphone et au clavier.

| Geste | Ce que fait l'élève | Exemples par matière |
|---|---|---|
| **Trier** | Range des étiquettes dans des cases. | Histoire : dates par siècle. SVT : animaux par groupe, attribut ou pas. Anglais : sujets avec ou sans -s. Français : natures de mots. |
| **Remettre dans l'ordre** | Touche les éléments dans le bon ordre. | Histoire : frise chronologique. Maths : étapes d'un calcul. Physique-chimie : étapes d'un protocole. Français : étapes d'un récit. |
| **Repérer** | Touche le bon mot ou le bon symbole dans un texte. | Maths : l'opération prioritaire. Français : le sujet d'un verbe. Langues : le mot fautif. Histoire : l'indice dans un document. |
| **Compléter** | Choisit le mot qui remplit un trou. | Français et langues : formes verbales. Physique-chimie : unités. SVT : légende d'un schéma décrit. |
| **Associer** | Relie deux colonnes. | Langues : mot et traduction. Histoire : date et événement. Physique-chimie : grandeur et unité. Géographie : pays et capitale. |

Chaque mauvaise réponse porte une **erreur type** de la brique (par exemple `nom_proche`, `annee_00`, `milieu`). C'est elle qui est expliquée à l'élève et remontée au moteur.

Gestes possibles plus tard, s'ils manquent au pilote : placer sur une frise graduée, placer sur une carte ou un schéma, lire un graphique. Ils demandent des images, donc plus de travail de préparation.

## 3. La brique : seule entrée d'une capsule

La capsule est entièrement générée à partir d'un fichier JSON. Les cinq exemples de `data/capsules/` montrent tous les champs.

| Champ | Contenu |
|---|---|
| `id_besoin`, `niveau`, `matiere`, `chapitre`, `besoin`, `diagnostic`, `objectif` | Ce que le moteur sait du besoin. |
| `statut` | `propose`, `valide`, `a_reviser`, `rejete` : les mêmes statuts que le reste du référentiel. |
| `erreurs` | Les erreurs types visées, chacune avec une phrase pour l'élève (« À surveiller : … »). |
| `situation` | Le texte, la question, et les choix des deux camarades (un correct, l'autre portant une erreur type). |
| `methode` | Trois règles avec exemple, et des réflexes. |
| `demonstration` | Un sujet et des étapes ; `[[…]]` surligne au tableau ; `prevoir` ajoute une question avant l'étape. |
| `activites` | Une liste de gestes du catalogue. |
| `quiz` | Questions à choix, chaque mauvaise option portant son erreur type, avec explication. |
| `retenir`, `seuils`, `revision_jours` | Ce que l'élève garde, et comment le verdict et la prochaine révision sont calculés. |

Dans le geste « repérer », `[[mot]]` est la cible, `<<mot|erreur>>` un piège relié à une erreur type, `{{mot}}` un mot souligné non cliquable (par exemple le verbe dont on cherche le sujet).

`tools/build_capsules.py` refuse une brique incohérente : une seule bonne réponse par question, chaque erreur type déclarée, chaque étiquette rangée dans une case qui existe, une seule cible par phrase à repérer, des seuils ordonnés.

## 4. Retour au moteur

À la fin du quiz, la capsule envoie à la page qui l'affiche un message `capsule:resultat` (aussi lisible dans `window.capsuleResultat`). On le voit en direct en bas de la démo. Il contient :

- `decision` : `valide`, `consolidation` ou `remediation`, et `prochaine_revision` ;
- `erreurs_dominantes` : les erreurs types, comptées sur la situation, les activités et le quiz ;
- `quiz.reponses[]`, chacune avec son `erreur` et sa `confiance` (`sur` ou `hesite`) ;
- `certitudes_erronees` : nombre de réponses fausses données avec certitude ;
- `activites[]` : réussites et erreurs par geste ; `demonstration.predictions` ;
- `defi`, `ressenti`, `demande_aide`, `reformulation`.

Règle du verdict, reprise de la capsule d'origine : taux de réussite au quiz comparé aux seuils ; un « acquis » redescend à « presque acquis » si l'élève a fait beaucoup d'erreurs pendant les activités **ou** s'est trompé en se disant sûr de lui.

Ce que le moteur peut en faire, sans nouvelle règle compliquée :

| Signal | Usage |
|---|---|
| `erreurs_dominantes` | Preuves rattachées aux erreurs types, comme les traces d'exercices aujourd'hui. |
| `certitudes_erronees > 0` | Hypothèse de difficulté plus solide : remédiation en priorité. |
| `decision` et `prochaine_revision` | Planifier la capsule suivante ou la révision. |
| `demande_aide` | Ouvrir la porte de sortie déjà en place (solution pas à pas et exercice jumeau). |

## 5. Pas de travail en plus pour le professeur

Le professeur ne rédige aucune capsule. Il **relit**, comme le reste.

1. **Préparation, la nuit** : `python -m app.cli prepare-capsules`. Pour chaque besoin qui n'a pas encore de capsule, l'IA rédige une brique à partir des passages du **cours validé** trouvés par la recherche (RAG), avec le même mécanisme que les reformulations d'indices. Besoins concernés : les **erreurs types du chapitre qui ont une intervention**. Jamais un exercice, jamais un prérequis d'une classe antérieure (ceux-ci ont leurs exercices de rappel).
2. **Vérification par le code** : structure de la brique, passages cités réellement fournis, et en mathématiques chaque calcul avec SymPy (chaque ligne de la démonstration vaut la précédente, « Combien vaut … ? » a la bonne réponse). Une brique qui échoue est rejetée d'office et n'arrive jamais au professeur.
3. **Relecture** : la brique arrive au statut « proposée » dans la file **« À valider »**, rubrique « Capsules à relire ». « Relire dans le lecteur » ouvre la capsule telle que l'élève la verra ; un clic la valide ou la rejette. Une capsule se relit toujours une par une, jamais en lot : c'est ce que l'élève verra, mot pour mot.
4. Seules les capsules **validées** sont proposées aux élèves. Une capsule validée sert à tous les élèves qui ont le même besoin.

Une capsule peut aussi être livrée avec le chapitre : une brique de `data/capsules/` dont le champ `cible` nomme le pack et une de ses erreurs types (`{"pack": "maths-equations-inequations-1", "type": "misconception", "code": "M02"}`) est importée au chargement du pack, au statut « proposée ». C'est le cas de la capsule « Quand le sens de l'inégalité change-t-il ? » pour M02 (diviser une inéquation par un nombre négatif sans changer le sens).

Les cinq autres briques de `data/capsules/` ont été rédigées par Claude pour montrer le format. Elles doivent être relues par un enseignant de chaque matière.

## 6. Proposition de pilote

Valider le format sur **une deuxième matière** avant de généraliser, avec une classe pendant deux à trois semaines. Le français (accord sujet-verbe) est le meilleur candidat : c'est la matière la plus éloignée du calcul, et elle utilise les gestes « repérer » et « compléter » sur du texte.

À observer pendant le pilote :

- part des élèves qui vont jusqu'au bilan, et durée réelle ;
- part des élèves qui choisissent un défi, qui prévoient à la démonstration, qui écrivent une phrase avec leurs mots ;
- si le verdict « acquis » se confirme sur les exercices suivants ;
- temps de relecture d'une brique par le professeur (objectif : moins de 5 minutes).

## 7. Dans l'application

### Quand une capsule est proposée (et quand elle ne l'est pas)

Une capsule porte toujours sur **une erreur type du chapitre**. Tous les exercices n'ont pas de capsule, et un exercice raté ne déclenche jamais de capsule. Le recommandeur (`backend/app/core/recommender.py`) n'en propose une que dans un cas :

| Règle | Cas opportun | Exemple |
|---|---|---|
| `capsule#1` | **Erreur type du chapitre qui a résisté à la remédiation** : elle a été confirmée, l'intervention prévue a été faite, l'erreur revient, et elle est signalée au professeur. | Tom a déjà suivi l'intervention I02, puis écrit encore « −2x < 6 donc x < −3 » : il reçoit la capsule « Quand le sens de l'inégalité change-t-il ? », en attendant le professeur. |

Les **prérequis des classes précédentes n'ont pas de capsule** : quand l'élève bloque, le moteur remonte au prérequis avec des exercices de rappel (`prereq#1`, `prereq#2`), puis revient au chapitre. La capsule passe avant cette remontée, puisqu'elle porte sur le chapitre lui-même.

Garde-fous : au plus **une capsule par jour** ; une capsule **réussie ne revient pas** ; une capsule « à reprendre » revient **une seule fois**, à la date de révision qu'elle a fixée ; une séquence de remédiation déjà commencée n'est jamais interrompue. Le résultat de la capsule est gardé et montré au professeur, qui a déjà été prévenu.

### Parcours

- **Élève** : dans « M'exercer », l'encadré « Une capsule pour toi » remplace l'exercice conseillé quand une capsule est proposée. La capsule s'ouvre dans le lecteur (`/moi/capsules/<id>`) ; « J'ai terminé » envoie le bilan, qui est enregistré (table `capsule_result`, immuable).
- **Professeur** : « À valider » → « Capsules à relire » → aperçu (`/cours/<cours>/capsules/<id>`) → valider ou rejeter. L'élève ne voit jamais le code du besoin ni la règle appliquée ; le professeur les voit dans « Pourquoi cet exercice ? ».

### API

| Route | Rôle |
|---|---|
| `GET /api/courses/{cours}/capsules` | Liste des capsules du chapitre (professeur). |
| `GET /api/courses/{cours}/capsules/{id}` | Aperçu : brique et passages cités (professeur). |
| `POST /api/courses/{cours}/capsules/{id}/decision` | `validate` ou `reject` (professeur), journalisé. |
| `GET /api/students/{id\|me}/next` | Peut renvoyer `kind: "capsule"` avec l'identifiant de la capsule. |
| `GET /api/students/me/capsules/{id}` | Brique d'une capsule validée (élève). |
| `POST /api/students/me/capsules/{id}/results` | Bilan envoyé par le lecteur (élève seulement). |

### Mettre à jour la VM

```bash
git pull                                    # à la racine du dépôt
cd backend
.venv/bin/alembic upgrade head              # migration 0009 : tables capsule et capsule_result
.venv/bin/python -m app.cli load-pack       # ajoute la capsule du chapitre sur M02 (à relire)
cd .. && ./scripts/dev.sh
```

Voir une capsule tout de suite, sans Qwen : la commande suivante valide la capsule du chapitre sur M02 et rejoue pour Tom le parcours qui la déclenche (l'erreur « −2x < 6 donc x < −3 » revient sur E10 alors qu'il a déjà suivi l'intervention I02). Tom voit ensuite « Une capsule pour toi » dans « M'exercer ».

```bash
cd backend
.venv/bin/python -m app.cli demo-capsule      # --student <identifiant> pour un autre élève
.venv/bin/python -m app.cli capsules-status   # diagnostic : migration, capsules en base, ce que le moteur conseille à Tom et pourquoi
```

Préparer les capsules des autres besoins avec Qwen, un soir (compter de 5 à 15 minutes par capsule sur CPU) :

```bash
cd backend                                  # depuis la racine du dépôt
.venv/bin/python -m app.cli prepare-capsules --provider ollama --only M01   # une seule, pour juger
.venv/bin/python -m app.cli prepare-capsules --provider ollama              # toutes celles qui manquent
```

### Pas encore fait

- Le résultat d'une capsule sur une **erreur type** n'agit pas encore sur le diagnostic : le professeur garde la main sur l'erreur signalée.
- L'analyse des cours est réglée pour les mathématiques ; une capsule de français demandera de la mesurer sur un vrai cours de français (pilote, § 6).
- La fiche élève côté professeur ne montre pas encore les capsules faites (le nombre d'élèves par capsule est dans `GET /api/courses/{cours}/capsules`).
