# Capsules interactives, toutes matières

*Décembre 2026. Proposition de conception avec un prototype qui fonctionne. Rien n'est encore branché dans l'application.*

Une capsule est un parcours de 8 minutes sur **un besoin précis** d'un élève (une erreur type repérée par le moteur). Elle part de la capsule « Priorités opératoires » proposée par Hafid et la généralise : **un seul lecteur**, **une brique de données par capsule**, et **un petit catalogue de gestes** réutilisés d'une matière à l'autre.

| Élément | Emplacement |
|---|---|
| Lecteur générique (une page HTML autonome) | [capsules/lecteur.html](../capsules/lecteur.html) |
| Démonstration avec 5 capsules (à ouvrir dans un navigateur) | [capsules/demo.html](../capsules/demo.html) |
| Briques d'exemple : maths, français, histoire, SVT, anglais | [data/capsules/](../data/capsules/) |
| Vérification des briques et construction de la démo | [tools/build_capsules.py](../tools/build_capsules.py) |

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

1. Le moteur repère un besoin (une erreur type active chez un ou plusieurs élèves).
2. L'IA rédige la brique à partir du **cours validé** du chapitre (fiches méthodes, exemples, erreurs types), avec le même mécanisme que les reformulations préparées la nuit. Elle reçoit le format de brique et la liste des gestes autorisés.
3. Le code vérifie la brique (`build_capsules.py`), puis, en maths, chaque calcul avec le moteur de domaine (SymPy). Une brique qui échoue n'est jamais montrée.
4. La brique arrive au statut `propose` dans la file **« À valider »** existante. Le professeur la parcourt dans le lecteur et valide d'un clic, ou la renvoie. Une brique déjà validée resservira à tous les élèves qui ont le même besoin.
5. Seules les briques `valide` sont proposées aux élèves.

Les cinq briques de ce dossier ont été rédigées par Claude pour montrer le format. Elles sont au statut `propose` et doivent être relues par un enseignant de chaque matière.

## 6. Proposition de pilote

Valider le format sur **une deuxième matière** avant de généraliser, avec une classe pendant deux à trois semaines. Le français (accord sujet-verbe) est le meilleur candidat : c'est la matière la plus éloignée du calcul, et elle utilise les gestes « repérer » et « compléter » sur du texte.

À observer pendant le pilote :

- part des élèves qui vont jusqu'au bilan, et durée réelle ;
- part des élèves qui choisissent un défi, qui prévoient à la démonstration, qui écrivent une phrase avec leurs mots ;
- si le verdict « acquis » se confirme sur les exercices suivants ;
- temps de relecture d'une brique par le professeur (objectif : moins de 5 minutes).

## 7. Ce qui reste à faire pour l'intégrer

Dans cet ordre, une fois la proposition acceptée :

1. **Stockage** : une table `capsule` (brique JSON, besoin visé, statut, provenance) et une table des résultats.
2. **Élève** : une page « Ma capsule » qui affiche le lecteur dans un cadre, récupère le `capsule:resultat` et l'envoie à `POST /api/capsules/{id}/resultat`.
3. **Moteur** : la recommandation propose une capsule validée quand l'erreur type visée est active, et lit son résultat comme une preuve.
4. **Professeur** : les briques dans la file « À valider », avec l'aperçu du lecteur.
5. **IA** : la rédaction automatique des briques à partir du cours validé.
