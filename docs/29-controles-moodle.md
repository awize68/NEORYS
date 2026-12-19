# 29. Contrôles préparés avec NEORYS, passés dans Moodle, analysés compétence par compétence

*Décembre 2026. Suite de docs/21 (Moodle, note seule). Décision : **Moodle reste intact**. Aucune extension n'est
installée dans Moodle ; le prof importe lui-même le fichier préparé.*

## Ce que voit le prof

Tableau de bord du cours → carte « Préparer un contrôle » → `/cours/<code>/controles`.

1. **Proposition argumentée.** Il coche une à quatre compétences du chapitre de travail. Pour chacune, NEORYS
   indique combien d'élèves sont fragiles ou pas encore observés. NEORYS propose ensuite deux questions par
   compétence, en difficulté croissante, et dit pourquoi : élèves fragiles, erreur type fréquente dans la classe.
2. **QCM tirés des erreurs types.** Chaque question propose la bonne réponse et celles que produisent les erreurs
   types du pack (détecteurs `answer_signature`, calculés par SymPy). Un mauvais choix trahit donc une erreur
   précise, par exemple « transposition sans changement de signe ».
3. **Modification libre.** Le prof peut retirer, remplacer (NEORYS propose d'autres questions sur la même
   compétence), réordonner, changer les points ou réécrire l'équation. Dans ce dernier cas, la bonne réponse et les
   choix sont recalculés.
4. **Validation.** La version validée est figée. Elle seule se télécharge et sert à l'analyse.
5. **Installation (trois étapes guidées à l'écran).** Télécharger `neorys-<repère>.xml`. Dans le cours Moodle :
   Banque de questions → Importer → format « Moodle XML ». Puis créer le test Moodle comme d'habitude avec ces
   questions (catégorie « NEORYS », étiquettes `neorys-C2`… pour un tirage au hasard par compétence).
6. **Résultats.** NEORYS les lit seul après la date de fin du test, en même temps que les notes Moodle (à chaque
   lancement d'un cours, chaque nuit par `moodle-sync`, ou par le bouton « Lire les résultats maintenant »). La carte
   montre la réussite par compétence (élèves en difficulté nommés), les erreurs types repérées et la réussite par
   question. Une question ratée par plus de 70 % de la classe est signalée.

Côté élève, rien de nouveau à apprendre : la maîtrise mise à jour oriente l'exercice conseillé et le parcours
« Mon tuteur » après la note (docs/21, docs/27).

## Comment un résultat Moodle devient une preuve

- Chaque question exportée porte en fin d'énoncé une ligne « Réf. NEORYS M9BHX-Q3 · C2 ». C'est elle qui fait
  reconnaître la question dans la correction lue dans Moodle, même si le prof la renomme. Une question sans
  repère est ignorée.
- Pour chaque tentative terminée, NEORYS lit les points de chaque question et le choix coché.
- **Seuils** : juste à partir de 80 % des points, faux sous 50 %. Entre les deux, ou sans note (correction manuelle
  en attente), le résultat est gardé mais ne compte pas.
- Un résultat net devient une **trace d'apprentissage « réponse finale seule »** (`learning_event`,
  `input_mode = final`, `client_meta.source = moodle_quiz`) : le choix de l'élève, analysé par le moteur comme un
  exercice. Preuve légère sur la compétence, erreur type quand le choix en est la signature, maîtrise recalculée,
  trace xAPI pseudonymisée. Le garde-fou habituel s'applique : une erreur isolée ne fait pas tomber une compétence
  maîtrisée, elle ouvre une vérification.
- Une équation réécrite par le prof est une variante que le moteur ne connaît pas : son résultat est affiché au
  prof mais ne devient pas une trace.
- Idempotent : une tentative déjà lue ne crée rien.

**Données gardées** (`class_test_result`) : tentative, question, compétence, fraction des points, choix (toujours
un texte proposé par NEORYS, jamais un texte libre de l'élève), erreur type, date. Le HTML de la correction
Moodle n'est pas conservé.

## Mise en place dans Moodle (administrateur Moodle, une fois)

En plus de la configuration de docs/21, autoriser pour le jeton du compte de service NEORYS les trois fonctions
de lecture suivantes (Administration du site → Serveur → Services web → Services externes → service NEORYS →
Fonctions) :

- `mod_quiz_get_quizzes_by_courses`
- `mod_quiz_get_user_attempts`
- `mod_quiz_get_attempt_review`

Le compte de service doit pouvoir relire les tentatives (capacité `mod/quiz:viewreports`, accordée au rôle
Gestionnaire ou Enseignant). Rien d'autre n'est modifié dans Moodle.

## Essayer sur la VM (sans Moodle)

```bash
cd /opt/NEORYS
git fetch origin && git checkout claude/project-thread-rx76v2 && git pull
cd backend
.venv/bin/alembic upgrade head                 # tables class_test et class_test_result
.venv/bin/python -m app.cli demo-moodle --tool-url http://<IP>:5173   # Moodle simulé (si pas déjà fait)
cd .. && ./scripts/dev.sh
```

1. Se connecter en `martin` / `demo`, ouvrir le cours 3e A, carte « Préparer un contrôle ».
2. Cocher C2 et C5, « Proposer les questions », relire, modifier, « Valider le contrôle ».
3. Dans un 2e terminal : `cd /opt/NEORYS/backend && .venv/bin/python -m app.cli demo-moodle-quiz`. Inès, Tom et
   Sami passent le test dans le Moodle simulé (Inès choisit les réponses des erreurs types, Sami répond juste) et
   NEORYS lit leurs résultats.
4. Recharger la page : réussite par compétence, erreurs types (Inès), réussite par question. La fiche d'Inès
   montre les nouvelles preuves.

## Tests automatiques

```bash
cd /opt/NEORYS/backend
.venv/bin/pytest -q tests/test_class_tests.py tests/test_lti.py
```

`test_class_tests.py` vérifie : choix issus des erreurs types, équation réécrite recalculée, fichier Moodle XML
(identifiant, repère, étiquettes, une seule bonne réponse), lecture de la correction au format de Moodle 5.1
(notes avec virgule), attente de la date de fin, traces et erreur type M01 reconnues, relecture sans doublon,
seuils.

## À vérifier sur un vrai Moodle de test (jamais celui de l'établissement)

Le format de la correction a été repris du code de Moodle 5.1 (`qtype_multichoice`), mais pas encore essayé sur
une vraie instance : import du fichier, lecture par le compte de service, choix coché retrouvé. Si le choix
n'était pas lisible, NEORYS se contente des points (preuve sans erreur type).
