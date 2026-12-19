# 27. Deux modes du tuteur : après le cours, après un contrôle

Le tuteur NEORYS n'accompagne pas l'élève de la même façon selon le moment.

| | Après le cours | Après un contrôle |
|---|---|---|
| Où | Dossier « Cours » → « S'exercer avec le tuteur », menu « M'exercer » | Relevé de notes → note en rouge, bouton « Mon tuteur » de Moodle (`/moi/notes/{id}`) |
| But | Préparation et entraînement | Combler les lacunes révélées par la note |
| Choix des exercices | Progression du chapitre, avec environ 3 exercices « confiance » sur 10 (recommandeur, `app/core/recommender.py`) | Seulement les compétences du contrôle qui posent problème (`app/services/remediation.py`) |
| Bandeau affiché | « Après le cours · préparation et entraînement » (vert) | « Après le contrôle · on travaille tes lacunes » (rouge) |
| « Exercice suivant » demandé au tuteur | Exercice suivant de la progression | Étape suivante du parcours de lacunes |

## Après un contrôle : le parcours centré sur les lacunes

Pour chaque compétence évaluée par le contrôle (deux au plus) :

1. **Où est la lacune ?**
   - Une compétence déjà maîtrisée en exercice n'est pas retravaillée : elle apparaît en « point fort ».
   - Si toutes l'étaient, la note contredit le tuteur. Elles sont toutes reprises « en conditions de contrôle », et l'élève voit pourquoi.
2. **D'où vient l'erreur ?** Le tuteur part de l'historique de l'élève :
   - **Reprendre l'erreur** : une erreur type est en cours chez l'élève. Il fait les exercices de l'intervention prévue par le chapitre pour cette erreur.
   - **Erreur déjà vue ?** : une erreur type avait été corrigée. Un exercice qui la fait ressortir vérifie qu'elle n'est pas revenue.
   - **Trouver l'erreur** : rien n'est connu. Un exercice « discriminant » distingue les erreurs types de cette compétence.
3. **Entraînement** de difficulté adaptée : le plus simple si la compétence est fragile, un niveau intermédiaire sinon.
4. **Vérification** comme au contrôle, à réussir seul, sans indice : l'exercice de vérification du chapitre, sinon le plus difficile.

Au plus 4 étapes par compétence. Tout est déterministe, choisi dans le catalogue validé du chapitre. L'élève ne voit jamais le nom des erreurs types, seulement le rôle de chaque étape. Le parcours est terminé quand toutes les étapes sont réussies depuis la note ; les parents en sont prévenus, comme avant.

Le guide « Comprendre » des parents (question « Que fait le tuteur NEORYS ? ») explique ces deux modes.

## API

- `GET /api/grades/me/{note}` : parcours après le contrôle. Champs ajoutés :
  - `mode: "after_test"` ;
  - `parts[].focus` (`weak` ou `contradicted`) et `parts[].steps[].kind` (`target`, `recheck`, `diagnose`, `practice`, `check`) ;
  - `strengths`, `contradicted` et `next`.
- `GET /api/grades/me/{note}/next` : étape suivante, au format de `/api/students/me/next`, avec le motif destiné à l'élève dans sa langue.
- `POST /api/tutor/ask` : champ `record` facultatif. Avec lui, « exercice suivant » donne l'étape du parcours de lacunes. Le journal note le mode.
- `GET /api/students/me/next` : `mode: "after_course"`.

Correction au passage : sans cours précisé, l'élève est envoyé vers la première matière qui a des chapitres NEORYS. Avant, une matière sans exercices (ajoutée par `demo-matieres`) donnait « Aucun pack associé à ce cours ».

## Installation

Rien à installer : pas de migration, pas de nouveau réglage. Mettre à jour le code, puis redémarrer le serveur.

## Tester

```bash
cd backend
python -m pytest tests/test_tutor_modes.py -q
```

Les tests vérifient :

- le tri des lacunes et des points forts, et le cas où la note contredit le tuteur ;
- le choix des étapes selon l'historique : erreur en cours, erreur déjà corrigée, rien de connu ;
- le parcours réel d'Inès (7/20) ;
- l'étape suivante, en français et en anglais, et la réponse du tuteur pendant le parcours ;
- le mode « après le cours » ;
- l'explication aux parents ;
- le cours par défaut quand l'élève a des matières sans chapitre NEORYS.

À la main, avec la démo (`seed-demo`, `demo-moodle`) :

1. Se connecter en `ines`, ouvrir « Relevé de notes », cliquer sur le 7/20. On voit le bandeau rouge, les étapes « Trouver l'erreur / Entraînement / Vérification », et le tuteur propose l'étape suivante.
2. Ouvrir ensuite « Cours » → Mathématiques → « S'exercer avec le tuteur ». On voit le bandeau vert, et les exercices de la progression.
