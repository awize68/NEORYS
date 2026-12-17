# 15 — Conseils à l'enseignant (lot S2 bis)

Référence : document de référence v1.3, section 9.6.

## But
Prévenir l'enseignant quand une **majorité d'élèves** bute sur la même partie du cours, et lui proposer des aides concrètes. L'enseignant décide toujours : rien n'est envoyé aux élèves sans son accord.

## Détection (par règles, sans modèle de langage)
Calculée à partir des diagnostics et des réponses déjà enregistrés, sur les élèves **actifs** du cours (ceux qui ont travaillé le chapitre).

- **Erreur type partagée** : part des élèves actifs concernés par une même erreur type persistante ≥ `teacher_advice.threshold` (0,4 par défaut) et nombre d'élèves ≥ `teacher_advice.min_students` (5 par défaut). Persistante = hypothèse confirmée, en résolution ou signalée, ou ouverte avec des preuves sur au moins deux exercices différents.
- **Exercice suspect** : au moins 80 % d'échecs (dernière réponse de chaque élève) sur un même exercice, avec au moins `min_students` élèves.

Les deux seuils sont des réglages en cascade (pays, organisation, établissement), modifiables et verrouillables comme les autres.

## Aides proposées
Tirées du contenu **validé** du chapitre : réexpliquer la notion (explication de l'erreur type), exemple travaillé, activité de remédiation, petits groupes (liste des élèves concernés), remédiation individuelle par le tuteur, vérifier l'énoncé (exercice suspect).

## Décision et suivi
- `POST /api/courses/{code}/advice/{id}/decision` : `accept` (avec l'aide choisie), `postpone` (le conseil revient dans 7 jours) ou `dismiss`.
- Accepter la remédiation individuelle crée une recommandation `intervention` signée par l'enseignant pour chaque élève concerné.
- Une difficulté prise en charge ou écartée ne redonne pas de conseil. Le suivi affiche la part d'élèves concernés au moment de la décision et maintenant.

## API et écrans
- `GET /api/courses/{code}/advice` : conseils ouverts et conseils suivis avec leur effet.
- `GET /api/home` : chaque carte de classe porte `advice_open` (pastille 💡 dans « Mes classes »).
- Écran du dossier : encadré « Conseils pour la classe » au-dessus des chapitres.
- Table `teacher_advice` (migration 0013).

## Nom de l'établissement
`PATCH /api/administration/institution` `{name}` (droit `institution.manage`). Le nom est saisi dans « Mon établissement » et affiché dans l'en-tête à côté de NEORYS.

## Voir la pastille sur la démo
La classe de démo n'a que 3 élèves, sous le seuil de 5. `python -m app.cli demo-advice` met 2 élèves sur 3 en erreur M02 et abaisse les seuils de l'établissement de démo (2 élèves, 50 %). Se connecter ensuite avec `martin` / `demo`. `python -m app.cli reset-demo` remet la démo d'origine.
