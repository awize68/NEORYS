# 21. Après une note : Moodle (LTI 1.3), « Ta note » et remédiation

## Ce que voit chacun

- **Élève** : dans chaque cours Moodle, un bouton « Mon tuteur ». Un clic ouvre NEORYS sans mot de passe,
  directement sur sa dernière note sous la moyenne (`/moi/notes/:id`) : la note, les compétences du contrôle
  (deux au plus) et un parcours court (exercices puis une vérification) fait avec le tuteur. Sous la moyenne,
  Moodle lui envoie aussi « Retravaille ce contrôle avec ton tuteur ». Dans NEORYS, la carte « Ta note » de
  l'accueil reprend ses notes Moodle et ses examens blancs. L'accès direct à NEORYS reste possible (hors connexion).
- **Professeur** : rien à faire. Sur « Suivre la classe », la carte « Contrôles lus dans Moodle » montre, par
  contrôle, la moyenne, les élèves sous la moyenne, prévenus, ayant commencé et terminé ; il peut corriger les
  compétences repérées par NEORYS (ou « Laisser NEORYS choisir »).
- **Responsable** : menu Outils → Moodle. Une plateforme par Moodle, déclarée une fois pour l'établissement.

## Mise en place dans Moodle (administrateur, une fois)

1. Administration du site → Plugins → Outils externes → Gérer les outils → configurer un outil manuellement :
   version LTI 1.3, les quatre adresses affichées par l'écran Moodle de NEORYS (URL de l'outil, connexion
   initiale, redirection, jeu de clés publiques), « Afficher dans le sélecteur d'activités et comme outil
   prédéfini », ouverture dans une nouvelle fenêtre, partage du nom et de l'identifiant de connexion.
2. Recopier dans NEORYS le Client ID et le Deployment ID donnés par Moodle.
3. Créer un compte de service « NEORYS » et un jeton de service web autorisé pour
   `gradereport_user_get_grade_items`, `core_user_get_users_by_field` et `core_message_send_instant_messages`.
4. Lecture des notes : à chaque lancement d'un cours, par le bouton de l'écran Moodle, ou chaque nuit :
   `python -m app.cli moodle-sync` (cron).

## Fonctionnement

- Lancement LTI 1.3 (`app/services/lti.py`) : `state` signé, `nonce` à usage unique, signature vérifiée avec les
  clés de Moodle, émetteur, audience, déploiement, version et type de message. Le compte est retrouvé par son
  identifiant Moodle, sinon par le même identifiant de connexion (comptes ENT ou créés à la main), sinon par
  l'e-mail pour un enseignant ; à défaut il est créé (élève : prénom et initiale, sans e-mail). La session
  s'ouvre par un ticket à usage unique de 90 s passé dans le fragment d'adresse (`/connexion/moodle#t=…`).
- Le cours Moodle se rattache seul au cours NEORYS au premier lancement (matière dans le titre, sinon le seul
  cours de la personne) ; un élève arrivé par Moodle rejoint la classe du cours.
- Notes (`app/services/moodle.py`) : ramenées au barème du pays (`grading` du pack pays, /20 en France),
  idempotentes ; un message par élève et par contrôle sous la moyenne (`pass_mark`).
- Compétences : rapprochement sémantique (plongements) entre le titre du contrôle et le référentiel des
  chapitres du cours ; un choix du professeur n'est jamais écrasé.
- Remédiation : exercices du chapitre de travail liés à chaque compétence ; une étape est faite quand l'élève la
  réussit après la note ; tout le parcours réussi clôt la remédiation.

## Essayer sans Moodle

`python -m app.cli demo-moodle --tool-url http://IP:5173` installe un Moodle simulé (cours 3e A, contrôle n°2 :
Inès 7/20, Tom 9/20, Sami 13,5/20). Le lancement passe par le vrai chemin LTI avec un jeton signé par la clé de
la plateforme simulée. Écran Moodle du Responsable → « Mon tuteur, comme ines ».

## HTTPS (obligatoire avec un vrai Moodle)

`./scripts/https.sh neorys.mon-lycee.fr` installe Caddy devant NEORYS et obtient un certificat Let's Encrypt
(le nom doit pointer vers la VM, ports 80 et 443 ouverts depuis Internet). Puis, dans l'écran Moodle du
Responsable, « Adresse de NEORYS » = `https://neorys.mon-lycee.fr`. Avec une simple adresse IP, le script pose un
certificat interne : utile pour essayer, mais les navigateurs l'avertissent et Moodle ne doit pas l'utiliser.
